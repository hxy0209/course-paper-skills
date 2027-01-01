"""Apply approved micro-edits to a fresh DOCX. Only simple main-body paragraphs, never fields or math."""
import argparse
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from docx.oxml import parse_xml
from docx.oxml.ns import qn
from lxml import etree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAIN = "word/document.xml"


def require(test, reason):
    if not test:
        raise ValueError(reason)


def paragraph_text(p, action):
    require(p.getparent().tag == W+"body", "not an ordinary body paragraph")
    allowed = {W+"pPr", W+"r"}
    if action == "continuation":
        allowed.add(qn("m:oMath"))
    require(all(el.tag in allowed for el in p), "contains an anchor, link or other complex structure")
    require(not any(el.tag in (W+"sectPr", W+"vanish", W+"webHidden", W+"numPr", W+"bidi")
                    or str(el.tag).endswith("PrChange") for el in p.iter()), "protected paragraph properties")
    if action == "continuation":
        # Only modify pPr. Existing inline math must stay opaque and in place.
        blocked = {W + name for name in ("p", "fldChar", "fldSimple", "instrText", "tab", "br", "cr",
                                          "drawing", "del", "ins", "moveFrom", "moveTo", "sdt")}
        require(not any(el.tag in blocked for child in p if child.tag != W+"pPr"
                        for el in child.iter()), "complex continuation")
        for obj in p.iter(W+"object"):
            ole = list(obj.iter("{urn:schemas-microsoft-com:office:office}OLEObject"))
            require(len(ole) == 1 and ole[0].get("ProgID", "").lower() == "equation.dsmt4"
                    and ole[0].get("Type") == "Embed", "non-math or linked object")
        children = [el for el in p if el.tag != W+"pPr"]
        require(children and children[0].tag == W+"r" and
                next((el.tag for el in children[0] if el.tag != W+"rPr"), None) == W+"t",
                "parameter explanation must start with text")
        return "".join(el.text or "" for el in p.iter(W+"t"))
    runs = p.findall(W+"r")
    require(runs and all(len(r.findall(W+"t")) == 1 and
            all(el.tag in (W+"rPr", W+"t") for el in r) for r in runs),
            "requires plain runs without fields, tabs, math, breaks or images")
    return "".join(r.findtext(W+"t") or "" for r in runs)


def set_text(r, s):
    t = r.find(W+"t")
    t.text = s
    if s.strip() != s:
        t.set(SPACE, "preserve")


def set_vertical(runs, start, end, sup):
    pos = 0
    for r in runs:
        text = r.findtext(W+"t") or ""
        left, right = max(start - pos, 0), min(end - pos, len(text))
        pos += len(text)
        if left >= right:
            continue
        # Split only the runs touched by this exact bracketed range.
        for segment, change in ((text[:left], False), (text[left:right], True), (text[right:], False)):
            if not segment:
                continue
            piece = deepcopy(r)
            set_text(piece, segment)
            if change:
                style = piece.get_or_add_rPr()
                require(not style.findall(W+"position"), "manual character positioning")
                style.get_or_add_vertAlign().set(qn("w:val"), "superscript" if sup else "baseline")
            r.addprevious(piece)
        r.getparent().remove(r)


def apply(p, step):
    action = step["action"]
    text = paragraph_text(p, action)
    require(text and text == step["text"], "paragraph text mismatch")
    runs = p.findall(W+"r")
    keys = {"p", "text", "action"}
    if action in ("superscript", "baseline"):
        keys.update(("start", "end"))
        a, b = step["start"], step["end"]
        require(type(a) is int and type(b) is int and 0 <= a < b <= len(text), "invalid offsets")
        require(re.fullmatch(r"\[\d+(?:[,\uFF0C-]\s*\d+)*\]", text[a:b]), "expect one numeric citation")
        set_vertical(runs, a, b, action == "superscript")
    elif action == "lead":
        last = runs[-1].findtext(W+"t") or ""
        core = re.sub(r"[，。；：,:;]?$", "", last.rstrip()).rstrip()
        require(core and re.search(r"[\w）】》)」”\]]$", core), "inspect the final run manually")
        set_text(runs[-1], core + "：")
    elif action == "continuation":
        require(text.startswith("其中，"), "expect an unindented parameter explanation")
        props = p.get_or_add_pPr()
        ind = props.get_or_add_ind()
        for key in ("hanging", "hangingChars", "start", "startChars"):
            ind.attrib.pop(W+key, None)
        for key in ("left", "leftChars", "firstLine", "firstLineChars"):
            ind.set(W+key, "0")
        spacing = props.get_or_add_spacing()
        for key in ("before", "beforeLines", "beforeAutospacing"):
            spacing.set(W+key, "0")
    else:
        raise ValueError("unknown action")
    require(set(step) == keys, "unsupported operation keys")


def patch(source, plan, dest):
    require(source.suffix.lower() == dest.suffix.lower() == ".docx", "expected .docx files")
    raw = source.read_bytes()
    require(isinstance(plan, dict) and set(plan) == {"sha256", "changes"}, "invalid plan")
    require(plan["sha256"] == hashlib.sha256(raw).hexdigest(), "wrong baseline SHA-256")
    require(isinstance(plan["changes"], list) and plan["changes"], "empty changes")
    with ZipFile(io.BytesIO(raw)) as z:
        require(len(set(z.namelist())) == len(z.namelist()), "duplicate parts")
        require(not any(k.lower().startswith("_xmlsignatures/") for k in z.namelist()), "signed document")
        xml = z.read(MAIN)
        require(b"<!DOCTYPE" not in xml.upper(), "unexpected DTD")
        doc = parse_xml(xml)
        require(doc.tag == W+"document", "unsupported DOCX namespace")
        if "word/settings.xml" in z.namelist():
            settings = ET.fromstring(z.read("word/settings.xml"), ET.XMLParser(resolve_entities=False, no_network=True))
            require(not any(el.tag in (W+"documentProtection", W+"trackRevisions", W+"writeProtection")
                            for el in settings), "check protection and tracked changes in Word")
        ps, depth, in_field = [], 0, set()
        for el in doc.iter():
            if el.tag == W+"p":
                ps.append(el)
                if depth:
                    in_field.add(len(ps))
            if el.tag == W+"fldChar":
                depth += {"begin": 1, "end": -1}.get(el.get(W+"fldCharType"), 0)
                require(depth >= 0, "unbalanced field")
        require(depth == 0, "unbalanced field")
        for step in plan["changes"]:
            require(isinstance(step, dict), "invalid operation")
            n = step["p"]
            require(type(n) is int and 1 <= n <= len(ps) and n not in in_field, "invalid or protected paragraph")
            try:
                apply(ps[n-1], step)
            except ValueError as exc:
                raise ValueError(f"p{n}: {exc}") from exc
        xml = ET.tostring(doc, encoding="UTF-8", xml_declaration=True, standalone=True)
        with dest.open("xb") as handle, ZipFile(handle, "w") as out:
            for item in z.infolist():
                data = xml if item.filename == MAIN else z.read(item)
                out.writestr(deepcopy(item), data)
    print(f"{len(plan['changes'])} edits applied. Compare the copy and inspect the exported PDF.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    try:
        patch(args.source, json.loads(args.plan.read_text(encoding="utf-8-sig")), args.dest)
    except (ValueError, KeyError, OSError, ET.LxmlError, BadZipFile) as exc:
        parser.error(str(exc))
