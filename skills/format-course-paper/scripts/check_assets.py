"""Read-only evidence for trusted DOCX and PDF files. No Office activation."""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import struct
import zipfile

from lxml import etree as ET

spec = importlib.util.spec_from_file_location("paper_inventory", Path(__file__).with_name("inspect_docx.py"))
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)
NS = dict(w="http://schemas.openxmlformats.org/wordprocessingml/2006/main",
          r="http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          a="http://schemas.openxmlformats.org/drawingml/2006/main",
          wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
          v="urn:schemas-microsoft-com:vml",
          asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main")


def xp(element, expression):
    return element.xpath(expression, namespaces=NS)


def check_doc(path, min_ppi, max_height):
    inv = core.inspect(path)
    flags = list(inv["issues"])
    sizes = []
    figures = []
    with zipfile.ZipFile(path) as archive:
        root = core.readxml(archive, "word/document.xml")
        links = core.readxml(archive, "word/_rels/document.xml.rels")
        rels = {item.get("Id"): item for item in links}
        if len(rels) != len(links):
            raise ValueError("duplicate relationship")
        def image(node, key):
            ids = xp(node, key)
            if len(ids) != 1 or ids[0] not in rels:
                raise ValueError("image relationship missing or ambiguous")
            rel = rels[ids[0]]
            target = core.internal_target("word", rel)
            if not target or not rel.get("Type", "").endswith("/image"):
                raise ValueError("not an embedded image")
            return target

        for i, node in enumerate(xp(root, "//w:drawing[.//asvg:svgBlip]"), 1):
            svg = image(node, ".//asvg:svgBlip/@r:embed")
            png = image(node, ".//a:blip/@r:embed")
            tree = core.readxml(archive, svg)
            if ET.QName(tree).localname != "svg" or tree.xpath('//*[local-name()="image"]'):
                flags.append(f"SVG {i}: verify embedded raster or invalid root")
            with archive.open(png) as fp:
                head = fp.read(24)
            if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
                raise ValueError("not a PNG preview")
            width, height = struct.unpack(">II", head[16:])
            cx = int(xp(node, ".//wp:extent/@cx")[0])
            cy = int(xp(node, ".//wp:extent/@cy")[0])
            if min(cx, cy, width, height) <= 0:
                raise ValueError("zero extent")
            ppi = min(width * 914400 / cx, height * 914400 / cy)
            if ppi < min_ppi:
                flags.append(f"SVG {i}: low resolution preview")
            figures.append(dict(svg=svg, sha256=core.digest(archive.read(svg)), preview=png,
                                pixels=[width, height], min_ppi=round(ppi, 2)))
        vml = len(xp(root, "//w:pict[not(ancestor::w:object)][.//v:imagedata]"))
        if vml:
            flags.append(f"{vml} VML pictures outside OLE: check fallback")
        bookmarks = set(xp(root, "//w:bookmarkStart/@w:name"))
        targets = xp(root, "//w:hyperlink/@w:anchor")
        for _, code in core.field_locations(root):
            match = re.match(r'^\s*(?:REF|PAGEREF|NOTEREF)\s+"?([\w.-]+)', code, re.I)
            if match:
                targets.append(match[1])
        for target in sorted(set(targets) - bookmarks):
            flags.append("missing bookmark: " + target)
        for rid in xp(root, "//w:hyperlink/@r:id"):
            if rid not in rels or not rels[rid].get("Type", "").endswith("/hyperlink"):
                flags.append("broken hyperlink: " + rid)
        for i, obj in enumerate(inv["math"], 1):
            if not obj["native_stream_parsed"]:
                flags.append(f"OLE {i}: native stream unverified")
            h = obj.get("height_pt")
            if h is None or h <= 0 or (obj["category"] in ("table", "inline") and h > max_height):
                flags.append(f"OLE {i}: review {obj['category']} height {h}pt")
            sizes.append(dict(order=i, category=obj["category"], height_pt=h,
                              native_sha256=obj.get("native_stream_sha256")))
    return dict(svg=figures, vml_pictures=vml, equations=sizes, bookmark_targets=len(targets),
                flags=flags, sha256=inv["sha256"])


def check_pdf(file, regions, output):
    import pymupdf as pdf
    records = []
    with pdf.open(file) as doc:
        for i, row in enumerate(regions, 1):
            n = int(row["page"])
            if not 1 <= n <= len(doc):
                raise ValueError("invalid page")
            page = doc[n-1]
            rect = pdf.Rect(row["rect"])
            if rect.is_empty or not page.rect.contains(rect) or rect.get_area() * 64 > 45000000:
                raise ValueError("invalid or excessive region")
            paths = [d for d in page.get_drawings() if (d["rect"] + (-.01, -.01, .01, .01)).intersects(rect)]
            fonts = sorted({s["font"] for s in page.get_texttrace() if rect.intersects(pdf.Rect(s["bbox"]))})
            images = []
            for item in page.get_image_info():
                box = pdf.Rect(item["bbox"])
                if box.intersects(rect):
                    images.append(dict(width=item["width"], height=item["height"],
                                       ppi_xy=[round(item["width"]*72/box.width, 1),
                                               round(item["height"]*72/box.height, 1)]))
            state = "REVIEW" if images or not paths else "VECTOR_CANDIDATE"
            records.append(dict(page=n, rect=list(rect), paths=len(paths), fonts=fonts,
                                bitmaps=images, status=state))
            for scale in (4, 8):
                page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=rect).save(
                    output / f"region-{i:03d}-{scale}x.png")
        return dict(pages=len(doc), regions=records,
                    internal_links=[(p.number+1, r.get("page", -1)+1) for p in doc
                                    for r in p.get_links() if r["kind"] == pdf.LINK_GOTO])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("docx", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--pdf", type=Path)
    ap.add_argument("--regions", type=Path)
    ap.add_argument("--min-ppi", type=float, default=300)
    ap.add_argument("--max-height", type=float, default=25)
    args = ap.parse_args()
    if bool(args.pdf) != bool(args.regions) or not all(math.isfinite(v) and v > 0 for v in (args.min_ppi, args.max_height)):
        ap.error("supply PDF and regions together and use positive finite thresholds")
    data = check_doc(args.docx, args.min_ppi, args.max_height)
    if args.baseline:
        old = check_doc(args.baseline, args.min_ppi, args.max_height)
        for field, key in [("equations", "native_sha256"), ("svg", "sha256")]:
            if [x[key] for x in old[field]] != [x[key] for x in data[field]]:
                data["flags"].append("changed sequence: " + field)
    args.output.mkdir(parents=True, exist_ok=False)
    if args.pdf:
        regions = json.loads(args.regions.read_text(encoding="utf-8-sig"))
        if not isinstance(regions, list) or not regions:
            ap.error("empty region list")
        data["pdf"] = check_pdf(args.pdf, regions, args.output)
        if any(x["status"] == "REVIEW" for x in data["pdf"]["regions"]):
            data["flags"].append("check PDF regions")
    (args.output / "audit.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    print("REVIEW" if data["flags"] else "NO_FLAGS", len(data["flags"]), "visual inspection required")
    return int(bool(data["flags"]))


if __name__ == "__main__":
    raise SystemExit(main())
