"""Read-only DOCX revision comparison with baseline paragraph hints, not a page or permission check."""
import argparse
import hashlib
import json
from difflib import SequenceMatcher
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAIN = "word/document.xml"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(path):
    with ZipFile(path) as z:
        if len(set(z.namelist())) != len(z.namelist()):
            raise ValueError("duplicate DOCX part names")
        parts = {p: sha(z.read(p)) for p in z.namelist() if not p.endswith("/")}
        if MAIN not in parts:
            raise ValueError("no word/document.xml")
        doc = ET.fromstring(z.read(MAIN), parser=ET.XMLParser(
            load_dtd=False, resolve_entities=False, no_network=True))
    if doc.tag != W + "document":
        raise ValueError("unsupported document namespace")
    # Ignore Word session stamps in the structural view only. Preserve exact hashes above.
    for elem in doc.iter():
        for key in list(elem.attrib):
            if key.startswith(W + "rsid"):
                del elem.attrib[key]
    paras = list(doc.iter(W + "p"))
    rows = []
    for i, p in enumerate(paras, 1):
        text = "".join(t.text or "" for t in p.iter(W + "t")
                       if next(t.iterancestors(W + "p")) is p)
        rows.append({"p": i, "xml": sha(ET.tostring(p, method="c14n", exclusive=True)),
                     "text": text, "table": any(True for _ in p.iterancestors(W + "tc"))})
    # Detect changes to the section/table structure outside the paragraphs as well.
    for p in reversed(paras):
        p.getparent().remove(p)
    return dict(file=path.name, sha256=sha(path.read_bytes()), part_hashes=parts,
                paragraphs=len(rows), nonparagraph=sha(ET.tostring(doc, method="c14n", exclusive=True))), rows


def compare(before, after, targets):
    a, x = snapshot(before)
    b, y = snapshot(after)
    if any(p < 1 or p > len(x) for p in targets):
        raise ValueError("target must be an existing 1-based paragraph of the baseline")
    pa, pb = a.pop("part_hashes"), b.pop("part_hashes")
    parts = {"added": sorted(pb.keys() - pa.keys()), "removed": sorted(pa.keys() - pb.keys()),
             "changed": sorted(k for k in pa.keys() & pb.keys() if pa[k] != pb[k])}
    details, changed = [], set()
    matcher = SequenceMatcher(None, [p["xml"] for p in x], [p["xml"] for p in y], autojunk=False)
    for op, i, j, k, m in matcher.get_opcodes():
        if op == "equal":
            continue
        left, right = x[i:j], y[k:m]
        changed.update(range(i + 1, j + 1))
        details.append(dict(operation=op, before=[r["p"] for r in left], after=[r["p"] for r in right],
                            after_baseline_p=i, same_text=[r["text"] for r in left] == [r["text"] for r in right],
                            before_hint=[r["text"][:48] for r in left], after_hint=[r["text"][:48] for r in right]))
    return dict(before=a, after=b, same_file=a["sha256"] == b["sha256"], parts=parts,
                structure_outside_paragraphs_changed=a["nonparagraph"] != b["nonparagraph"],
                paragraph_differences=details, targets=sorted(targets),
                outside_targets=sorted(changed - targets) if targets else None,
                targets_without_xml_change=sorted(targets - changed) if targets else None,
                inserted_paragraphs=[n for d in details if d["operation"] == "insert" for n in d["after"]],
                note="主文档段号与 inspect_docx.py 一致。增删、相同段落、嵌套文本框和软件重存会影响定位。"
                     "所有新段、非正文部件和表节结构另核。段内仍须查改动内容。图片、样式或嵌入变化可不改段落。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after", "report"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--target", type=int, action="append", default=[],
                        help="baseline paragraph number, repeat for more targets")
    args = parser.parse_args()
    try:
        data = compare(args.before, args.after, set(args.target))
        with args.report.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except (OSError, ValueError, BadZipFile, ET.LxmlError) as exc:
        parser.error(str(exc))
    print(json.dumps({"same_file": data["same_file"], "changed_blocks": len(data["paragraph_differences"]),
                      "outside_targets": data["outside_targets"], "parts": {k: len(v) for k, v in data["parts"].items()}}))


if __name__ == "__main__":
    main()
