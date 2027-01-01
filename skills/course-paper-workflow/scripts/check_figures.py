#!/usr/bin/env python3
"""只读清点图件交接材料。用 --returned 额外核正式 Origin 导出。不会启动软件或运行来稿代码。"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def fields(obj, *keys):
    require(isinstance(obj, dict), "条目应为对象")
    for key in keys:
        require(isinstance(obj.get(key), str) and obj[key].strip(), f"缺非空字段 {key}")


def local(root, item, directory=False):
    require(isinstance(item, str) and item.strip(), "路径须为字符串")
    rel = Path(item.replace("\\", "/"))
    require(rel.parts and not rel.anchor and ":" not in item and ".." not in rel.parts,
            "请用项目内相对路径")
    p = (root / rel).resolve()
    require(p.is_relative_to(root), "路径超出项目目录")
    require(p.is_dir() if directory else p.is_file() and p.stat().st_size > 0,
            f"未找到所需目录或非空文件 {item}")
    return p


def svg_check(p, warn):
    require(p.suffix.lower() == ".svg", "需提供 SVG 源件")
    raw = p.read_text(encoding="utf-8-sig")
    require(not re.search(r"<!\s*(DOCTYPE|ENTITY)", raw, re.I), "先移除 DTD 或实体声明")
    svg = ET.fromstring(raw)
    tag = lambda s: s.rsplit("}", 1)[-1].lower()
    require(tag(svg.tag) == "svg", "文件根元素应为 SVG")
    if not svg.get("viewBox"):
        warn("缺 viewBox，核查缩放")
    shapes = {"path", "circle", "line", "polyline", "rect", "polygon", "ellipse"}
    seen, words = set(), []
    for node in svg.iter():
        kind = tag(node.tag)
        seen.add(kind)
        require(kind not in {"script", "foreignobject"}, "含脚本或外部对象")
        for key, value in node.attrib.items():
            attr = tag(key)
            require(not attr.startswith("on"), "含事件处理属性")
            if attr in {"href", "src"}:
                require(value.strip().startswith("#") or
                        (kind == "image" and value.lower().startswith("data:image/")),
                        "图件依赖外部资源")
        if kind == "text":
            words.append("".join(node.itertext()).strip())
    require(seen & shapes, "未见可编辑几何元素，请核查是否整图位图套壳")
    require(any(words), "未见可编辑文字，请另交未转曲的源版")
    if re.search(r"@import|url\(\s*['\"]?(?!#|['\"]#)(?:https?:|file:|//)", raw, re.I):
        raise ValueError("样式依赖外部资源")
    if "image" in seen:
        warn("含图像，核查主体是否仍为矢量")
    if not re.search(r"[\u3400-\u9fff]", "".join(words)):
        warn("未识别到中文文字")
    if ("宋体" not in raw and "SimSun" not in raw) or "Times New Roman" not in raw:
        warn("源中未同时声明宋体和 Times New Roman，核对实际文字与字体")


def sources(row):
    src = row.get("sources")
    require(isinstance(src, list) and src, "需可定位的 sources")
    for item in src:
        fields(item, "ref", "locator")
        require(any(isinstance(item.get(k), str) and item[k].strip() for k in ("doi", "url")),
                "需 DOI 或正式链接")


def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def origin(row, root, returned, warn):
    fields(row, "type", "data", "sha256", "recipe", "template")
    typ = row["type"]
    require(typ in ("simulation", "theory", "measured", "literature"), "未知的数据类型")
    if typ in ("simulation", "theory") or "code" in row:
        fields(row, "code")
        local(root, row["code"])
    if typ == "literature" or row.get("sources"):
        sources(row)
    if row.get("raw") is not None:
        local(root, row["raw"])
    data = local(root, row["data"])
    if returned or row.get("output_dir"):
        require(row["template"].strip() not in {"待定", "待选", "?"}, "请补记实际模板")
    require(digest(data) == row["sha256"].lower(), "作图表 SHA-256 不符，请查版本并重新核对提案")
    cols = row.get("columns")
    require(isinstance(cols, list) and cols, "缺列定义")
    for col in cols:
        fields(col, "name", "role", "unit")
        require(col["role"].strip().lower() not in {"?", "待定", "uncertain", "待确认"}, "仍有歧义列")
    names = [c["name"] for c in cols]
    require(len({k.strip() for k in names}) == len(cols), "列名重复")
    if data.suffix.lower() == ".csv":
        with data.open(encoding="utf-8-sig", newline="") as src:
            read = csv.reader(src, strict=True)
            require(next(read, None) == names, "CSV 表头、列序或列覆盖不一致")
            count, missing = 0, False
            for values in read:
                if not values:
                    continue
                require(len(values) == len(cols), f"CSV 第 {read.line_num} 行列数不符")
                missing |= any(not x.strip() for x in values)
                count += 1
            require(count, "CSV 无数据行")
            if missing:
                warn("CSV 有空值，核查缺测处理")
    else:
        warn("仅校验表文件摘要，请另核工作表、列序、数值与映射")
    if row["template"] == "stacked_bar":
        require(len(names) >= 3, "堆叠图至少需要类别和两个分量")
        if any(re.search(r"(?:^total(?:$|[ _-])|总计|合计)", n, re.I) for n in names[1:]):
            warn("检查总计是否误作堆叠分量")
    if not returned and not row.get("output_dir"):
        warn("待本机 Origin 执行或提供正式工程，当前仅核对交接输入")
        return
    fields(row, "output_dir")
    base = local(root, row["output_dir"], directory=True)
    signatures = {"opju": (), "png": (b"\x89PNG\r\n\x1a\n",), "pdf": (b"%PDF-",),
                  "tif": (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")}
    for ext, signatures_ok in signatures.items():
        p = local(base, "result." + ext)
        if signatures_ok:
            with p.open("rb") as stream:
                require(stream.read(8).startswith(signatures_ok), f"{ext} 文件头不符")
    for filename in ("render-plan.json", row.get("verify_report", "origin_verify_report.json")):
        meta = json.loads(local(base, filename).read_text(encoding="utf-8-sig"))
        require(isinstance(meta, dict) and meta, f"核对计划或回读报告 {filename}")
        require(meta.get("ok") is not False and meta.get("passed") is not False and
                str(meta.get("status", "")).lower() not in ("error", "fail", "failed", "blocked"),
                f"{filename} 报告异常")


def audit(doc, root, returned):
    require(isinstance(doc, dict) and isinstance(doc.get("figures"), list) and doc["figures"],
            "需非空 figures 数组")
    result = dict(count=len(doc["figures"]), errors=[], warnings=[],
                  scope="仅结构清点。来源许可、科学含义、实际渲染、Origin 确认及独立重开须另核。")
    seen = set()
    for n, row in enumerate(doc["figures"], 1):
        ident = str(n)
        try:
            fields(row, "id", "kind", "purpose", "caption")
            ident = row["id"].strip()
            require(ident.casefold() not in seen, "图件 id 重复")
            seen.add(ident.casefold())
            warn = lambda msg: result["warnings"].append(f"{ident} {msg}")
            if row["kind"] == "diagram":
                fields(row, "mode", "basis", "svg")
                require(row["mode"] in ("adapted", "synthesis", "original"), "未知示意图来源")
                if row["mode"] != "original" or row.get("sources"):
                    sources(row)
                svg_check(local(root, row["svg"]), warn)
            elif row["kind"] == "origin":
                origin(row, root, returned, warn)
            elif row["kind"] == "photo":
                fields(row, "file", "basis")
                local(root, row["file"])
                if row.get("sources"):
                    sources(row)
            else:
                raise ValueError("未知 kind")
        except (OSError, ValueError, RuntimeError, ET.ParseError, csv.Error) as exc:
            result["errors"].append(f"{ident} {exc}")
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("index", type=Path)
    cli.add_argument("--returned", action="store_true", help="对每幅 Origin 图要求同批正式输出")
    args = cli.parse_args()
    try:
        doc = json.loads(args.index.read_text(encoding="utf-8-sig"))
        result = audit(doc, args.index.resolve().parent, args.returned)
        code = int(bool(result["errors"]))
    except (OSError, ValueError, RuntimeError) as exc:
        result, code = {"errors": [str(exc)]}, 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
