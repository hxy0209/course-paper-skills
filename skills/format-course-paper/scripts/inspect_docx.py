"""Read-only DOCX template and object inventory. No Word activation. Python 3.10+, lxml, optional olefile."""
import argparse, hashlib, io, json, posixpath, re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile
from lxml import etree as ET
try:
    import olefile
except ImportError:
    olefile = None

W="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
N={"w":W,"r":"http://schemas.openxmlformats.org/officeDocument/2006/relationships",
   "v":"urn:schemas-microsoft-com:vml","o":"urn:schemas-microsoft-com:office:office",
   "m":"http://schemas.openxmlformats.org/officeDocument/2006/math"}
CFB=bytes.fromhex('D0CF11E0A1B11AE1')
MAIN="word/document.xml"
RID="{%s}id"%N["r"]
VAL="{%s}val"%W
LABEL=re.compile(r"[（(][A-Za-z]?\d+(?:[.\-–－]\d+)*[a-z]?[）)]",re.I)
PART=r"word/(?:document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml"
def xp(e,path):
    return e.xpath(path,namespaces=N)
def xml(e):
    if e is None:
        return None
    return compact(e)
def compact(e):
    d={ET.QName(k).localname:v for k,v in e.attrib.items() if 'rsid' not in k}
    children=[{ET.QName(x).localname:compact(x)} for x in e if isinstance(x.tag,str)]
    if children: d["_children"]=children
    return d
def readxml(z,n):
    return ET.fromstring(z.read(n),parser=ET.XMLParser(resolve_entities=False,load_dtd=False,no_network=True))
def digest(b):
    return hashlib.sha256(b).hexdigest()
def field_locations(root):
    stack, codes=[],[]
    for el in root.iter():
        if el.tag=="{%s}fldSimple"%W:
            codes.append((el,el.get("{%s}instr"%W,"")))
        elif el.tag=="{%s}fldChar"%W:
            kind=el.get("{%s}fldCharType"%W)
            if kind=="begin":stack.append((el,[]))
            elif kind=="end" and stack:
                start,parts=stack.pop()
                codes.append((start,"".join(parts)))
        elif el.tag=="{%s}instrText"%W and stack:
            stack[-1][1].append(el.text or "")
    codes.extend((start,"".join(s)) for start,s in stack)
    return codes
def fieldcodes(root):
    return [code for _,code in field_locations(root)]
def styleid(p):
    return next(iter(xp(p,"./w:pPr/w:pStyle/@w:val")),"")

def ancestor(el,tag):
    return next(el.iterancestors("{%s}%s"%(W,tag)),None)

def style_value(el,path):
    node=el.find(path,N)
    return node.get(VAL) if node is not None else None

class Styles:
    """Resolve individual properties, stopping at broken or ambiguous inheritance."""
    def __init__(self,root):
        self.root=root
        self.styles={}
        self.defaults={}
        for style in root.findall("w:style",N):
            sid=style.get("{%s}styleId"%W,"")
            self.styles[sid]=style if sid not in self.styles else None
            if style.get("{%s}default"%W,"").lower() in ("1","true","on"):
                self.defaults[style.get("{%s}type"%W)]=sid

    def resolve(self,owner,chains,kind,key,fallback=None):
        path=f"w:{kind}/w:{key}"
        node=owner.find(path,N)
        for family,sid in chains:
            if node is not None:break
            sid=sid if sid is not None else self.defaults.get(family)
            seen=set()
            while sid is not None:
                style=self.styles.get(sid)
                if style is None or sid in seen or style.get("{%s}type"%W,family)!=family:
                    return None
                seen.add(sid)
                if family=="table" and style.find("w:tblStylePr/"+path,N) is not None:
                    return None  # conditional cell style needs Word's effective formatting
                node=style.find(path,N)
                if node is not None:break
                sid=style_value(style,"w:basedOn")
        if node is None:
            node=self.root.find(f"w:docDefaults/w:{kind}Default/"+path,N)
        if node is None:return fallback
        return node.get(VAL,"1" if key=="pageBreakBefore" else None)

    def run(self,r,p):
        chains=[("character",style_value(r,"w:rPr/w:rStyle")),
                ("paragraph",style_value(p,"w:pPr/w:pStyle"))]
        tbl=ancestor(p,"tbl")
        if tbl is not None:chains.append(("table",style_value(tbl,"w:tblPr/w:tblStyle")))
        align=self.resolve(r,chains,"rPr","vertAlign","baseline")
        size=self.resolve(r,chains,"rPr","sz")
        return dict(valign=align if align in ("superscript","subscript","baseline") else "unknown",
                    size_half_pt=int(size) if size and re.fullmatch(r"[0-9]{1,5}",size) else None)

def paragraph_text(p,styles=None):
    # No synthetic spaces for tabs, breaks or objects. Nested textbox paragraphs own their text.
    chunks,runs=[],[]
    offset=0
    last=None
    for t in p.iter("{%s}t"%W):
        if ancestor(t,"p") is not p or not t.text:continue
        chunks.append(t.text)
        if styles is not None:
            r=ancestor(t,"r")
            if r is None or ancestor(r,"p") is not p:
                runs.append(dict(start=offset,valign="unknown",size_half_pt=None))
                last=None
            elif r is not last:
                runs.append(dict(start=offset,**styles.run(r,p)))
                last=r
            runs[-1]["end"]=offset+len(t.text)
        offset+=len(t.text)
    return "".join(chunks),runs

class Locations:
    """Part-local XML ordinals, not rendered pages, columns or Word range offsets."""
    def __init__(self,root,part,paragraphs):
        self.part=part
        self.ps=xp(root,"//w:p")
        self.pos={p:i for i,p in enumerate(self.ps,1)}
        self.tables={t:i for i,t in enumerate(xp(root,"//w:tbl"),1)}
        self.texts=[r["text"] for r in paragraphs] if part==MAIN else [paragraph_text(p)[0] for p in self.ps]

    def locate(self,el):
        p=el if el.tag=="{%s}p"%W else ancestor(el,"p")
        n=self.pos.get(p)
        loc=dict(part=self.part,p=n if self.part==MAIN else None,part_p=n)
        if n is not None:
            offset=0
            for t in p.iter():
                if t is el:break
                if t.tag=="{%s}t"%W and ancestor(t,"p") is p:offset+=len(t.text or "")
            loc["offset"]=offset
        tc=ancestor(el,"tc")
        if tc is not None:
            tr=ancestor(tc,"tr")
            loc["cell"]=dict(table=self.tables.get(ancestor(tc,"tbl")),
                             row=1+len(xp(tr,"preceding-sibling::w:tr")) if tr is not None else None,
                             column=1+len(xp(tc,"preceding-sibling::w:tc")))
        return loc

    def candidate(self,el,index):
        rec=self.locate(el)
        p=ancestor(el,"p")
        tc=ancestor(el,"tc")
        rec.update(index=index,style=styleid(p) if p is not None else "",in_table=tc is not None,
                   layout_table_candidate=False,category="unknown",reason="缺少段落",context={})
        n=rec["part_p"]
        if not n:return rec
        text=self.texts[n-1]
        at=rec["offset"]
        rec["context"]=dict(before=text[max(0,at-48):at],after=text[at:at+48],
                            previous=self.texts[n-2][-48:] if n>1 else "",
                            next=self.texts[n][:48] if n<len(self.texts) else "")
        if self.part!=MAIN or xp(el,"ancestor::w:del | ancestor::w:moveFrom | ancestor::w:txbxContent | ancestor::*[local-name()='AlternateContent']"):
            rec["reason"]="非主文档、修订、文本框或替代表示，需核对显示范围"
            return rec
        clean=re.sub(r"\s+","",text)
        alone=not clean or LABEL.fullmatch(clean)
        single=len(xp(p,".//o:OLEObject | .//m:oMath"))==1 and not xp(p,".//w:drawing | .//w:pict")
        if tc is not None:
            tr=ancestor(tc,"tr")
            cells=xp(tr,"./w:tc") if tr is not None else []
            if len(cells) in (2,3) and tc is cells[-2] and single and not clean:
                labels=[re.sub(r"\s+","","".join(xp(c,".//w:t/text()"))) for c in cells]
                if LABEL.fullmatch(labels[-1]) and not any(labels[:-1]) and len(xp(tr,".//o:OLEObject | .//m:oMath"))==1:
                    rec.update(category="display",layout_table_candidate=True,reason="独占单元格且相邻末格仅有编号，疑似布局表")
                    rec["context"]["label"]=labels[-1]
                    return rec
            rec.update(category="table",reason="位于表格单元格，需排除其他布局表")
        elif alone and single:
            rec.update(category="display",reason="段内仅一处公式对象，另有编号或无文字")
        elif not alone and re.search(r"\w",clean) and rec["style"].lower()!="mtdisplayequation":
            rec.update(category="inline",reason="与正文文字同段")
        else:
            rec["reason"]="混合对象、标点或样式不明"
        return rec

def document_marks(root,loc,styles,result):
    for b in xp(root,"//w:bookmarkStart | //w:bookmarkEnd"):
        result["bookmarks"].append(dict(**loc.locate(b),kind=ET.QName(b).localname,
                                        id=b.get("{%s}id"%W),name=b.get("{%s}name"%W)))
    breaks=result["break_locations"]
    for br in xp(root,"//w:br | //w:cr"):
        breaks.append(dict(**loc.locate(br),kind=br.get("{%s}type"%W,"textWrapping")))
    for p in loc.ps:
        before=styles.resolve(p,[("paragraph",styleid(p) or None)],"pPr","pageBreakBefore")
        if before and before.lower() in ("1","true","on"):
            breaks.append(dict(**loc.locate(p),kind="pageBreakBefore"))
    for sect in xp(root,"//w:p/w:pPr/w:sectPr"):
        breaks.append(dict(**loc.locate(sect),kind="section",section_type=style_value(sect,"w:type") or "nextPage"))
    fields=Counter()
    for start,code in field_locations(root):
        typ=re.match(r"\s*([A-Za-z0-9_.]+)",code)
        en=re.match(r"\s*(?:ADDIN\s+)?(EN\.[\w.]+|ENDNOTE)\b",code,re.I)
        key=en[1] if en else typ[1] if typ else "unknown"
        if key.upper() in ("SEQ","MACROBUTTON") and len(code.split())>=2:
            key+=" "+code.split()[1][:48]
        fields[key.upper()]+=1
        result["field_locations"].append(dict(**loc.locate(start),kind=key.upper(),
                                              instruction_sha256=digest(code.encode("utf-8"))))
    result["fields"][loc.part]=dict(fields)

def internal_target(folder,rel):
    if rel.get("TargetMode","Internal").lower()!="internal" or not rel.get("Target"):return None
    return posixpath.normpath(posixpath.join(folder,unquote(rel.get("Target")))).lstrip("/")

def inventory_media(z,names,result):
    # Include targets referenced by other parts (e.g. chart workbooks) in the orphan check.
    targets=set()
    for name in sorted(names):
        if name.startswith("word/media/") and not name.endswith("/"):
            result["media"][name]=dict(size=z.getinfo(name).file_size,sha256=digest(z.read(name)),locations=[])
        if name.endswith(".rels"):
            folder=posixpath.dirname(posixpath.dirname(name))
            targets.update(internal_target(folder,r) for r in readxml(z,name))
    result["unreferenced_embeddings"]=sorted(n for n in names-targets
                                            if n.startswith("word/embeddings/") and not n.endswith("/"))
    for name in result["unreferenced_embeddings"]:
        result["issues"].append(f"unreferenced embedding {name}")

def check_native(b,rec,problem):
    rec["sha256"]=digest(b)
    rec["cfb_signature_valid"]=b.startswith(CFB)
    if not rec["cfb_signature_valid"]:problem("invalid CFB signature")
    if olefile is None:
        marker="Equation Native".encode("utf-16le") in b
        rec["native_status"]="marker_only" if marker else "marker_missing"
        if not marker:problem("no Equation Native marker")
        return
    try:
        with olefile.OleFileIO(io.BytesIO(b)) as ole:
            length=ole.get_size("Equation Native")
            rec["native_stream_size"]=length
            stream=ole.openstream("Equation Native").read()
            if length<=0 or len(stream)!=length:
                rec["native_status"]="invalid_stream"
                problem("invalid Equation Native")
            else:
                rec.update(native_status="read_nonempty",native_stream_parsed=True,
                           native_stream_sha256=digest(stream))
    except Exception as exc:
        rec["native_status"]="parse_failed"
        problem("cannot parse Equation Native: "+str(exc))

def inspect_objects(z,names,root,loc,result):
    part=loc.part
    issues=result["issues"]
    folder=posixpath.dirname(part)
    relfile=posixpath.join(folder,"_rels",posixpath.basename(part)+".rels")
    rels={}
    ambiguous=set()
    if relfile in names:
        for r in readxml(z,relfile):
            rid=r.get("Id")
            if not rid:continue
            if rid in rels:
                ambiguous.add(rid)
                issues.append(f"{part} duplicate relationship {rid}")
            rels[rid]=r
    # Record image locations for comparisons. No image is itself an equation.
    for el in xp(root,"//*[@r:embed or @r:link or @r:id or @o:relid]"):
        for attr in (RID,"{%s}embed"%N["r"],"{%s}link"%N["r"],"{%s}relid"%N["o"]):
            rid=el.get(attr)
            if rid not in rels or not rels[rid].get("Type","").endswith("/image"):continue
            name=internal_target(folder,rels[rid])
            if name in result["media"]:
                result["media"][name]["locations"].append(dict(**loc.locate(el),rid=rid))
    objects=xp(root,"//o:OLEObject")
    used={o.get(RID) for o in objects}
    used.update(xp(root,"//w:objectEmbed/@r:id | //w:objectLink/@r:id"))
    for rid,rel in rels.items():
        if rid not in used and rel.get("Type","").endswith("/oleObject"):
            result["unused_ole_relationships"].append(dict(part=part,rid=rid,target=internal_target(folder,rel)))
            issues.append(f"{part} unused oleObject relationship {rid}")
    for obj in xp(root,"//w:object[not(.//o:OLEObject or .//w:objectEmbed or .//w:objectLink)]"):
        result["objects_without_ole"].append(loc.locate(obj))
    for attr in ("ObjectID","ShapeID"):
        ids=Counter(o.get(attr) for o in objects if o.get(attr))
        for key,n in ids.items():
            if n>1:issues.append(f"{part} duplicate {attr} {key} on {n} objects")
    for i,o in enumerate(objects,1):
        pid=o.get("ProgID","")
        rid=o.get(RID)
        if pid.lower()!="equation.dsmt4":
            result["other_ole"].append([part,i,pid])
            result["other_ole_locations"].append(dict(**loc.locate(o),index=i,prog_id=pid,rid=rid,
                embedding=internal_target(folder,rels[rid]) if rid in rels else None,
                possible_legacy_math=bool(re.match(r"^(Equation|MathType)(\.|$)",pid,re.I))))
            continue
        rec=loc.candidate(o,i)
        rec.update(id=o.get("ObjectID"),shape_id=o.get("ShapeID"),type=o.get("Type"),rid=rid,
                   preview=None,preview_status="unresolved_shape",native_status="no_embedding",
                   native_stream_parsed=False,cfb_signature_valid=None)
        result["math"].append(rec)
        def problem(msg):
            issues.append(f"{part} object {i} {msg}")
        def target(rel_id,kind):
            rel=rels.get(rel_id)
            if rel_id in ambiguous:status="ambiguous_relationship"
            elif rel is None:status="missing_relationship"
            elif rel.get("TargetMode","Internal").lower()!="internal":status="linked"
            elif not rel.get("Type","").endswith("/"+kind):status="wrong_relationship"
            else:
                name=internal_target(folder,rel)
                if name in names and z.getinfo(name).file_size:return name,"nonempty"
                problem(f"missing or empty target {name}")
                return None,"empty_target" if name in names else "missing_target"
            problem("missing, linked or wrong "+kind)
            return None,status
        if rec["type"]!="Embed":problem("not embedded")
        binary,status=target(rid,"oleObject")
        rec.update(embedding=binary,embedding_status=status,embedded=bool(binary and rec["type"]=="Embed"))
        if binary:check_native(z.read(binary),rec,problem)
        shapes=xp(o,"ancestor::w:object[1]//v:shape")
        ids=[s for s in shapes if s.get("id") and s.get("id")==o.get("ShapeID")]
        if len(ids)!=1:
            problem("inspect shape / alternate preview")
        else:
            for dim in ("height", "width"):
                value = re.search(r"(?:^|;)\s*" + dim + r"\s*:\s*(\d+(?:\.\d+)?)\s*pt\b", ids[0].get("style",""), re.I)
                if value:
                    rec[dim + "_pt"] = float(value[1])
            im=xp(ids[0],".//v:imagedata/@r:id")
            if len(im)!=1:
                rec["preview_status"]="unresolved_image"
                problem("inspect preview")
            else:
                rec["preview_rid"]=im[0]
                rec["preview"],rec["preview_status"]=target(im[0],"image")
                if rec["preview"]:rec["preview_sha256"]=digest(z.read(rec["preview"]))

def check_sharing(result):
    hashes=defaultdict(set)
    usage=Counter(x["embedding"] for x in result["math"]+result["other_ole_locations"] if x["embedding"])
    for x in result["math"]:
        name=x["embedding"]
        x["shared_embedding"]=usage[name]>1 if name else None
        if name:hashes[x["sha256"]].add(name)
    for name,n in usage.items():
        if n>1:result["issues"].append(f"{name} shared by {n} objects, verify edit independence")
    # Repeated symbols may legitimately have identical bytes in independent parts.
    result["duplicate_embedding_content"]={h:sorted(paths) for h,paths in hashes.items() if len(paths)>1}

def inspect(path):
    result=dict(file=path.name,sha256=digest(path.read_bytes()),sections=[],styles={},paragraphs=[],fields={},
                math=[],issues=[],omml_by_part={},other_ole=[],olefile_available=bool(olefile),
                omml=[],other_ole_locations=[],bookmarks=[],field_locations=[],media={},break_locations=[],
                unused_ole_relationships=[],objects_without_ole=[],
                math_scope="按部件 XML 初筛 Equation.DSMT4，图片不计入。类别及布局表需人工复核。"
                           "仅查预览关系和非空文件。解析指读取非空 Equation Native 流，未解码公式。"
                           "未核对 PDF 显示或在 Word 与 MathType 中抽测编辑、保存和重开。")
    issues=result["issues"]
    with ZipFile(path) as z:
        bad=z.testzip()
        if bad:raise ValueError("CRC: "+bad)
        names=set(z.namelist())
        if len(names)!=len(z.namelist()): issues.append("Duplicate DOCX part name")
        inventory_media(z,names,result)
        doc=readxml(z,"word/document.xml")
        if ET.QName(doc).namespace!=W:
            raise ValueError("Unsupported namespace. Inspect this DOCX with Word, do not infer zero counts.")
        st=ET.Element("{%s}styles"%W)
        if "word/styles.xml" in names:
            st=readxml(z,"word/styles.xml")
            result["docDefaults"]=xml(st.find("w:docDefaults",N))
            for el in xp(st,"./w:style"):
                result["styles"][el.get("{%s}styleId"%W,"")]=xml(el)
        styles=Styles(st)
        ps=xp(doc,"//w:p")
        pos={p:i+1 for i,p in enumerate(ps)}
        for sect in xp(doc,"//w:sectPr[not(ancestor::w:sectPrChange)]"):
            parents=xp(sect,"ancestor::w:p[1]")
            result["sections"].append(dict(ends_at=pos[parents[0]] if parents else "body",properties=xml(sect)))
        result["tables"]=len(xp(doc,"//w:tbl"))
        for p in ps:
            text,runs=paragraph_text(p,styles)
            first=p.find("w:r/w:rPr",N)
            result["paragraphs"].append(dict(p=pos[p],style=styleid(p),text=text,runs=runs,
                table=bool(xp(p,"ancestor::w:tc")),pPr=xml(p.find("w:pPr",N)),sample_rPr=xml(first),
                tabs=len(xp(p,".//w:r/w:tab")),breaks=xp(p,".//w:br/@w:type"),
                ole=len(xp(p,".//o:OLEObject")),drawings=len(xp(p,".//w:drawing"))))
        for part in sorted(n for n in names if re.fullmatch(PART,n)):
            root=doc if part=="word/document.xml" else readxml(z,part)
            loc=Locations(root,part,result["paragraphs"])
            document_marks(root,loc,styles,result)
            omml=xp(root,"//m:oMath")
            result["omml_by_part"][part]=len(omml)
            for i,eq in enumerate(omml,1):
                result["omml"].append(dict(**loc.candidate(eq,i),text="".join(xp(eq,".//m:t/text()"))))
            inspect_objects(z,names,root,loc,result)
        check_sharing(result)
        categories=Counter(x["category"] for x in result["math"])
        result["endnote_fields"]=sum(v for f in result["fields"].values() for k,v in f.items() if k.startswith(("EN.","ENDNOTE")))
        result["summary"]=dict(paragraphs=len(ps),sections=len(result["sections"]),tables=result["tables"],
            dsmt4=len(result["math"]),omml=sum(result["omml_by_part"].values()),
            math_candidates={k:categories[k] for k in ("display","inline","table","unknown")},
            layout_table_candidates=sum(x["layout_table_candidate"] for x in result["math"]),
            native_streams_parsed=sum(x["native_stream_parsed"] for x in result["math"]),
            endnote=result["endnote_fields"],issues=len(issues))
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    data=inspect(args.docx)
    with args.output.open("x",encoding="utf-8") as fp: json.dump(data,fp,ensure_ascii=False,indent=1)
    print(json.dumps(data["summary"]))
    raise SystemExit(1 if data["issues"] else 0)
