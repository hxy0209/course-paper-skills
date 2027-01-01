"""Compare a scan_pdf.py summary with actual PDF identity and optional per-page inspection notes.
This checks bookkeeping, never the visual accuracy of a review. Python 3.10+, standard library.
"""
import argparse
import hashlib
import json
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load(path):
    def unique(pairs):
        d = dict(pairs)
        require(len(d) == len(pairs), "duplicate JSON key")
        return d
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(data, dict), "expected a JSON object")
    return data


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def check(pdf, scan, baseline=None, notes=None):
    sha = digest(pdf)
    count = scan.get("page_count")
    require(type(count) is int and count > 0, "invalid page_count")
    require(isinstance(scan.get("pages"), list), "missing scan pages")
    require(scan.get("sha256") == sha, "scan does not match the current PDF")
    old = scan.get("baseline")
    require(old is None or isinstance(old, dict), "invalid baseline")
    pair = old is not None
    require(pair or baseline is None, "scan lacks a baseline; run scan_pdf.py with --baseline")
    issues, flags = [], []
    if pair:
        require(type(old.get("page_count")) is int and old["page_count"] > 0, "invalid baseline page_count")
        if baseline is None:
            issues.append("baseline file not supplied for identity verification")
        else:
            require(digest(baseline) == old.get("sha256"), "wrong baseline PDF")
        if old.get("sha256") == sha:
            flags.append("identical files: do not claim a revision")
        if old["page_count"] != count:
            flags.append("page count changed: align by content and check added/removed pages")
        if scan.get("uncompared_pages"):
            flags.append("pages without direct pixel comparisons: verify separately")
    marks = {}
    if notes is not None:
        require(notes.get("sha256") == sha, "review notes belong to a different PDF")
        expected = old.get("sha256") if pair else None
        require(notes.get("baseline_sha256") == expected, "review notes use a different comparison")
        marks = notes.get("pages")
        require(isinstance(marks, dict), "notes.pages must map page numbers to observations")
    else:
        flags.append("no visual review notes provided; only scan coverage is available")

    seen, unmeasured, pending, rows = set(), [], [], []
    regions_total = regions_recorded = 0
    for page in scan["pages"]:
        require(isinstance(page, dict), "invalid page entry")
        n = page.get("page")
        require(type(n) is int and 1 <= n <= count and n not in seen, "out-of-range or duplicate page")
        seen.add(n)
        areas = page.get("regions")
        require(isinstance(areas, list), f"invalid page {n} regions")
        names = []
        for area in areas:
            require(isinstance(area, dict) and has_text(area.get("name")), f"unnamed region on page {n}")
            names.append(area["name"])
        require(len(set(names)) == len(names), f"duplicate region on page {n}")
        if not names:
            unmeasured.append(n)
        review = marks.get(str(n), {})
        require(isinstance(review, dict), f"invalid notes for page {n}")
        evidence = review.get("regions", {})
        require(isinstance(evidence, dict), f"invalid region notes for page {n}")
        extra = sorted(evidence.keys() - set(names))
        if extra:
            issues.append(f"page {n}: notes address unmapped regions {extra}")
        missing = [key for key in names if not has_text(evidence.get(key))]
        regions_total += len(names)
        regions_recorded += len(names) - len(missing)
        gaps = [a["name"] for a in areas if a.get("empty") or a.get("hints") or a.get("line_gaps")]
        visual = has_text(review.get("visual"))
        comparison = has_text(review.get("comparison")) if pair else None
        if not visual or missing or comparison is False:
            pending.append(n)
        rows.append(dict(page=n, visual_note=visual, comparison_note=comparison,
                         missing_region_notes=missing, inspect_spacing=gaps,
                         empty_page=page.get("empty_page"), pixels_equal=page.get("pixels_equal"),
                         outside_changes=page.get("outside_regions", {}).get("changed_pixels")))
    absent = sorted(set(range(1, count+1)) - seen)
    if marks.keys() - {str(n) for n in seen}:
        issues.append("notes reference pages missing from the scan")
    if absent:
        issues.append("missing pages in scan")
    if notes is not None and pending:
        issues.append("incomplete visual or comparison notes")
    if unmeasured:
        flags.append("pages with no configured regions: check layout or document the exception")
    return dict(sha256=sha, page_count=count, pages_scanned=len(seen), missing_pages=absent,
                unmeasured_pages=unmeasured, pending_visual_pages=sorted(pending + absent),
                regions_scanned=regions_total, regions_with_notes=regions_recorded,
                issues=issues, flags=flags, pages=rows,
                note="Only configured regions and supplied records are counted. Confirm real columns, "
                     "layout, findings, exceptions and revision identity separately.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("summary", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--notes", type=Path)
    args = parser.parse_args()
    try:
        out = check(args.pdf, load(args.summary), args.baseline, load(args.notes) if args.notes else None)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return int(bool(out["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
