#!/usr/bin/env python3
"""Flag inconsistent PDF evidence records. This does not check the truth of claims."""
import argparse
import csv
import json
import re
from pathlib import Path

FIELDS = "source_id sha256 read_state claim_id pdf_page locator claim support".split()


def check(inventory, evidence):
    data = json.loads(inventory.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise ValueError("inventory must have a files array")
    issues, pages, by_id, by_hash, claims = [], {}, {}, {}, {}
    for n, item in enumerate(data["files"], 1):
        if not isinstance(item, dict):
            raise ValueError(f"inventory file {n}: invalid record")
        if item.get("error"):
            issues.append(f"inventory file {n}: inaccessible PDF")
            continue
        h, p = item.get("sha256"), item.get("pages")
        if not isinstance(h, str) or not re.fullmatch("[0-9a-fA-F]{64}", h) or type(p) is not int or p < 1:
            raise ValueError(f"inventory file {n}: invalid hash or page count")
        if pages.setdefault(h.lower(), p) != p:
            raise ValueError(f"inventory file {n}: inconsistent page count for identical PDF")
        if item.get("extraction_errors"):
            issues.append(f"inventory file {n}: verify pages with extraction errors")
    if not pages:
        issues.append("no readable PDFs in inventory")

    with evidence.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        keys = reader.fieldnames or []
        if not set(FIELDS) <= set(keys) or len(keys) != len(set(keys)) or "" in keys:
            raise ValueError("expected unique columns including " + ",".join(FIELDS))
        for row in reader:
            line = f"CSV line {reader.line_num}"
            if None in row or None in row.values():
                raise ValueError(f"{line}: wrong column count")
            sid, h, state, cid, page, loc, claim, support = (row[k].strip() for k in FIELDS)
            h = h.lower()
            if not sid or h not in pages:
                issues.append(f"{line}: missing source ID or unknown PDF version")
                continue
            if by_id.setdefault(sid, (h, state)) != (h, state):
                issues.append(f"{line}: inconsistent source version or reading state")
            if by_hash.setdefault(h, sid) != sid:
                issues.append(f"{line}: one PDF assigned multiple source IDs")
            if state not in ("full", "partial", "abstract", "pending"):
                issues.append(f"{line}: invalid reading state")
            elif state != "full":
                issues.append(f"{line}: not read in full")
            if not any((cid, page, loc, claim, support)):
                continue  # Registering an unused source without attributing a claim.
            if not all((cid, loc, claim)):
                issues.append(f"{line}: missing claim ID, claim or locator")
            elif claims.setdefault(cid, claim) != claim:
                issues.append(f"{line}: one claim ID assigned different statements")
            if not re.fullmatch("[1-9][0-9]*", page) or len(page) > len(str(pages[h])) or int(page) > pages[h]:
                issues.append(f"{line}: invalid or out-of-range PDF page")
            if support in ("insufficient", "conflict"):
                issues.append(f"{line}: {support} evidence")
            elif support == "conditional":
                if not row.get("conditions", "").strip():
                    issues.append(f"{line}: conditional support requires conditions")
            elif support != "direct":
                issues.append(f"{line}: invalid support label")
    for h in sorted(pages.keys() - by_hash.keys()):
        issues.append(f"missing evidence record for PDF {h[:12]}")
    return {"unique_pdfs": len(pages), "sources": len(by_id), "claims": len(claims), "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        report = check(args.inventory, args.evidence)
    except (OSError, csv.Error, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(report, indent=2))
    return int(bool(report["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
