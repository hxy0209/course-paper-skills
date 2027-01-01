"""Build a reviewable Markdown inventory and optional temporary OMML carrier. Never edit the template."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET

def pandoc(args, data):
    proc = subprocess.run(["pandoc", *args], input=data, capture_output=True)
    if proc.returncode:
        raise SystemExit(proc.stderr.decode("utf-8", "replace"))
    return proc.stdout, proc.stderr.decode("utf-8", "replace")

NUMERIC = re.compile(r"\[\s*\d+(?:\s*[-–—,，、]\s*\d+)*\s*\]")


def simple_text(inlines):
    if not all(isinstance(x, dict) and x.get("t") in ("Str", "Space", "SoftBreak") for x in inlines):
        return ""
    return "".join(x["c"] if x["t"] == "Str" else " " for x in inlines)


def preserve_superscripts(nodes):
    """Recognize literal numeric HTML superscripts in parsed text only. Never touch code blocks."""
    i = 0
    while i < len(nodes):
        node = nodes[i]
        if isinstance(node, dict) and node.get("t") == "RawInline" and node["c"][0] == "html" \
                and node["c"][1].strip().lower() == "<sup>":
            j = i + 1
            while j < len(nodes) and nodes[j].get("t") in ("Str", "Space", "SoftBreak"):
                j += 1
            if j < len(nodes) and nodes[j].get("t") == "RawInline" and nodes[j]["c"][0] == "html" \
                    and nodes[j]["c"][1].strip().lower() == "</sup>" \
                    and NUMERIC.fullmatch(simple_text(nodes[i+1:j])):
                nodes[i:j+1] = [{"t": "Superscript", "c": nodes[i+1:j]}]
        i += 1


def prepare(source, out, carrier=False):
    raw = source.read_bytes()
    src = raw.decode("utf-8-sig")
    # No filters, network resources, raw HTML execution or external bibliographies.
    content, warnings = pandoc(["--sandbox","--from=markdown+tex_math_dollars+tex_math_single_backslash-smart-citations-yaml_metadata_block",
                                "--to=json"], src.encode("utf-8"))
    doc = json.loads(content)
    manifest = dict(source=source.name, sha256=hashlib.sha256(raw).hexdigest(),
                    blocks=[], math=[], images=[], tables=[], superscript_candidates=[], notes=[], pandoc_messages=[warnings] if warnings else [])
    notes = manifest["notes"]
    def walk(obj, path, table=False):
        if isinstance(obj, list):
            preserve_superscripts(obj)
            for i, child in enumerate(obj):
                walk(child, path+[i], table)
            return
        if not isinstance(obj, dict):
            return
        t, c = obj.get("t"), obj.get("c")
        if t == "Superscript" and NUMERIC.fullmatch(simple_text(c)):
            manifest["superscript_candidates"].append(dict(path=path, table=table, text=simple_text(c)))
        if t == "Note" and len(c) == 1 and c[0].get("t") in ("Para", "Plain"):
            if NUMERIC.fullmatch("[" + simple_text(c[0]["c"]) + "]"):
                notes.append([path, "数字脚注可能来自网页上标写法，回查原稿确定是否属于引文，不自动改号"])
        if t == "Math":
            display = c[0]["t"] == "DisplayMath"
            rawtex = c[1]
            match = re.search(r"\\tag\*?\s*\{([^{}]+)\}\s*$", rawtex) if display else None
            tex, tag = (rawtex[:match.start()].strip(),match[1]) if match else (rawtex,None)
            if re.search(r"\\(?:tag|label|ref|eqref)\b",tex):
                notes.append([path, "核对公式内编号与交叉引用"])
            manifest["math"].append(dict(index=len(manifest["math"])+1, path=path, display=display,
                                         table=table, tag=tag, latex=tex, source_tex=rawtex))
            c[1] = tex
        elif t == "Image":
            token = "COURSEFIG%04d" % (len(manifest["images"])+1)
            manifest["images"].append(dict(path=path,token=token,target=c[2][0],caption=c[1]))
            obj.update(t="Str",c=token)
        elif t in ("RawInline","RawBlock"):
            notes.append([path,"检查未解析的 "+str(c[0])+" 片段，载体仅作中间稿"])
            obj.update(t="Str" if t=="RawInline" else "Para",c="COURSE_RAW" if t=="RawInline"
                       else [{"t":"Str","c":"COURSE_RAW"}])
        else:
            if t=="Table":
                manifest["tables"].append(path)
            if c is not None:
                walk(c,path+["c"],table or t=="Table")
    for i,b in enumerate(doc["blocks"]):
        manifest["blocks"].append([i,b["t"],b["c"][0] if b["t"]=="Header" else None])
        walk(b,[i])
    if doc.get('meta'):
        notes.append(["meta","复核标题或元数据是否属于正文"])
        doc["meta"]={}
    manifest["math_candidates"] = {
        "display": sum(m["display"] and not m["table"] for m in manifest["math"]),
        "inline": sum(not m["display"] and not m["table"] for m in manifest["math"]),
        "table": sum(m["table"] for m in manifest["math"]),
    }
    tags = [m["tag"] for m in manifest["math"] if m["tag"]]
    if len(tags)!=len(set(tags)):
        notes.append(["tag","发现同名公式标签，核对编号范围"])
    out.mkdir(parents=True,exist_ok=False)
    def save():
        (out/"source.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    save()
    if carrier:
        temp=out/"temporary_omml.docx"
        _, warn=pandoc(["-f","json","-t","docx","-o",str(temp)],json.dumps(doc).encode())
        if warn:
            manifest["pandoc_messages"].append(warn)
        with zipfile.ZipFile(temp) as z:
            total=sum(len(ET.fromstring(z.read(n)).findall(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"))
                      for n in z.namelist() if n in ("word/document.xml","word/footnotes.xml","word/endnotes.xml"))
        manifest["carrier_oMath"]=total
        if total != len(manifest["math"]):
            notes.append(["carrier","公式载体与源清单数量不同，按原文逐项修复后再转换"])
        save()
    print(json.dumps({k:len(manifest[k]) for k in ("blocks","math","images","tables","notes","pandoc_messages")}))
    return 1 if notes or manifest["pandoc_messages"] else 0

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--carrier",action="store_true",help="also export a temporary OMML carrier, never a final paper")
    a=p.parse_args()
    raise SystemExit(prepare(a.source,a.out,a.carrier))
