"""逐页渲染 PDF，按实际版心区域估测余量和空隙，可对照旧稿。

python scan_pdf.py 稿件.pdf 新目录 [--regions regions.json] [--baseline 旧稿.pdf]
区域 JSON 按 1 起算页码覆盖 default，[] 表示该页不测留白。例如
{"default":[{"name":"正文","rect":[50,60,540,775],"line_pt":14}],"1":[]}
用 PDF 显示页面左上角为原点，向右、下为正，所有坐标与行距单位为磅。
跨栏表前后单独框出正文，测到表题上沿或表底线为止。避免页眉、页脚进入区域。
--baseline 仅按页码对照，重排后须人工对齐。差异图在淡化的新页上标红变化像素。
依赖 PyMuPDF 与 numpy。图形、底纹、字序都可能影响结果，须目视复核。
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import fitz
import numpy as np

SCALE = 2
DPI = 72 * SCALE


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pixel_box(rect):
    return tuple(round(v * SCALE) for v in rect)


def validate(regions, doc):
    if not isinstance(regions, dict):
        raise ValueError("区域配置必须是 JSON 对象")
    valid = {"default"} | {str(n + 1) for n in range(len(doc))}
    if set(regions) - valid:
        raise ValueError(f"区域配置页码不符 {sorted(set(regions) - valid)}")
    for key, items in regions.items():
        if not isinstance(items, list):
            raise ValueError(f"{key} 的区域必须为列表")
        names = set()
        for r in items:
            if not isinstance(r, dict) or set(r) != {"name", "rect", "line_pt"}:
                raise ValueError(f"{key} 区域需要 name、rect 和 line_pt")
            name, box, line = r["name"], r["rect"], r["line_pt"]
            if not isinstance(name, str) or not name.strip() or name in names:
                raise ValueError(f"{key} 区域名需非空且唯一")
            names.add(name)
            if (not isinstance(box, list) or len(box) != 4
                    or not all(type(x) in (int, float) and math.isfinite(x) for x in [*box, line])
                    or line <= 0 or fitz.Rect(pixel_box(box)).is_empty):
                raise ValueError(f"{key} {name} 坐标或行距无效")
    result = []
    for n, page in enumerate(doc, 1):
        items = regions.get(str(n), regions.get("default", []))
        for r in items:
            if not page.rect.contains(fitz.Rect(r["rect"])):
                raise ValueError(f"第{n}页 {r['name']} 的坐标超出页界 {page.rect}")
        result.append(items)
    return result


def measure(ink, r):
    x0, y0, x1, y1 = pixel_box(r["rect"])
    rows = np.flatnonzero(ink[y0:y1, x0:x1].any(axis=1)) + y0
    if not rows.size:
        return dict(r, empty=True, line_gaps=[], hints=["区域内无可见笔画，核对截图与坐标"])
    top = max(0, float(rows[0])/SCALE - r["rect"][1])
    tail = max(0, r["rect"][3] - float(rows[-1]+1)/SCALE)
    gaps = np.diff(rows) - 1
    line_gaps = [
        dict(gap_pt=int(gaps[j])/SCALE, gap_start_y=int(rows[j]+1)/SCALE,
             gap_end_y=int(rows[j+1])/SCALE)
        for j in np.flatnonzero(gaps >= r["line_pt"] * SCALE)
    ]
    start = end = None
    largest = 0.0
    if gaps.size and gaps.max() > 0:
        j = int(gaps.argmax())
        start, end = float(rows[j]+1)/SCALE, float(rows[j+1])/SCALE
        largest = end - start
    hints = [name + "达到所设行距" for name, v in
             [("上余量", top), ("下余量", tail), ("栏内空隙", largest)] if v >= r["line_pt"]]
    return dict(r, empty=False, top_pt=round(top, 2), tail_pt=round(tail, 2),
                gap_pt=largest, gap_start_y=start, gap_end_y=end, line_gaps=line_gaps, hints=hints)


def render(page):
    gray = page.get_pixmap(dpi=DPI, colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(gray.samples, dtype=np.uint8).reshape(gray.height, gray.width) < 200


def rgb(page, path):
    pix = page.get_pixmap(dpi=DPI, colorspace=fitz.csRGB, alpha=False)
    pix.save(str(path))
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)


def diff_stats(mask, x0=0, y0=0):
    """差异框用全页坐标，右、下边界不含在框内。"""
    count = int(np.count_nonzero(mask))
    box = None
    if count:
        xs = np.flatnonzero(mask.any(axis=0))
        ys = np.flatnonzero(mask.any(axis=1))
        box = [(x0 + int(xs[0])) / SCALE, (y0 + int(ys[0])) / SCALE,
               (x0 + int(xs[-1]) + 1) / SCALE, (y0 + int(ys[-1]) + 1) / SCALE]
    return dict(changed_pixels=count, diff_bbox_pt=box)


def compare_page(page, prior, current, info, out, warnings):
    n = info["page"]
    info["pixels_equal"] = None
    if prior is None:
        warnings.append(f"第{n}页缺少同页码旧页，未作像素对照。")
        return None
    filename = f"baseline_{n:03d}.png"
    previous = rgb(prior, out / filename)
    info.update(baseline_image=filename, baseline_size_pt=list(prior.rect[2:]),
                baseline_rotation=prior.rotation)
    if page.rect != prior.rect or page.rotation != prior.rotation or current.shape != previous.shape:
        warnings.append(f"第{n}页尺寸或旋转不一致，跳过像素和留白变化对照，须核对两版原图。")
        return None
    mask = np.any(current != previous, axis=2)
    info.update(diff_stats(mask))
    info["pixels_equal"] = info["changed_pixels"] == 0
    if not info["pixels_equal"]:
        overlay = current // 2 + 127
        overlay[mask] = (255, 0, 0)
        diff = fitz.Pixmap(fitz.csRGB, overlay.shape[1], overlay.shape[0], overlay.tobytes(), False)
        diff.set_dpi(DPI, DPI)
        info["diff_image"] = f"diff_{n:03d}.png"
        diff.save(str(out / info["diff_image"]))
    return mask


def compact(page):
    return "".join(page.get_text().split())


def scan(doc, old, areas, out):
    data = dict(input=Path(doc.name).name, metadata=doc.metadata, page_count=len(doc),
                sha256=sha256(doc.name), renderer=f"PyMuPDF {fitz.VersionBind}", dpi=DPI,
                pages=[], unmeasured_pages=[], warnings=[],
                note="灰度小于200视为笔画。坐标和长度单位为磅。line_gaps 列出达到行距的内部空隙。"
                     "留白仅作提示，逐页逐区目视复核。")
    if old is not None:
        data["baseline"] = dict(input=Path(old.name).name, metadata=old.metadata,
                                sha256=sha256(old.name), page_count=len(old),
                                page_count_delta=len(doc)-len(old))
        data.update(same_file=data["sha256"] == data["baseline"]["sha256"],
                    changed_pages=[], uncompared_pages=[],
                    comparison_note="same_file 仅比较全文件 SHA-256。pixels_equal 仅比较同页码、同尺寸"
                                    "及旋转的 RGB 渲染，未能完整比较时为 null。去空白文字或像素一致"
                                    "均不能证明内容相同。差异框为全页 [左,上,右,下]，右、下不含。"
                                    "红色标记变化像素。重叠区域各自统计，outside_regions 按并集取补，"
                                    "无区域时计全页。")
        if len(old) != len(doc):
            data["warnings"].append(f"旧稿{len(old)}页，新稿{len(doc)}页，页数不同，须复核分页和页序。")
        before = [compact(p) for p in old]
    after = []
    for n, (page, items) in enumerate(zip(doc, areas), 1):
        filename = f"page_{n:03d}.png"
        current = rgb(page, out / filename)
        ink = render(page)
        text = compact(page)
        after.append(text)
        info = dict(page=n, image=filename, size_pt=[round(x, 3) for x in page.rect[2:]],
                    rotation=page.rotation, empty_page=not bool(ink.any()), characters=len(text), regions=[])
        if not items:
            data["unmeasured_pages"].append(n)
        mask = old_ink = None
        if old is not None:
            prior = before[n-1] if n <= len(old) else None
            info["text_equal_no_whitespace"] = None if not text or not prior else text == prior
            info["baseline_characters"] = len(prior) if prior is not None else None
            old_page = old[n-1] if n <= len(old) else None
            mask = compare_page(page, old_page, current, info, out, data["warnings"])
            if mask is None:
                data["uncompared_pages"].append(n)
            else:
                if info["changed_pixels"]:
                    data["changed_pages"].append(n)
                outside = mask.copy()
                if items:
                    old_ink = render(old_page)
        for r in items:
            item = measure(ink, r)
            if mask is not None:
                x0, y0, x1, y1 = pixel_box(r["rect"])
                item.update(diff_stats(mask[y0:y1, x0:x1], x0, y0))
                outside[y0:y1, x0:x1] = False
                previous = measure(old_ink, r)
                for field in ("top_pt", "tail_pt", "gap_pt"):
                    if field in previous and field in item:
                        item["delta_" + field] = round(item[field] - previous[field], 2)
            info["regions"].append(item)
        if mask is not None:
            info["outside_regions"] = diff_stats(outside)
        data["pages"].append(info)
    if old is not None:
        for n in range(len(doc) + 1, len(old) + 1):
            rgb(old[n-1], out / f"baseline_{n:03d}.png")
            data["uncompared_pages"].append(n)
        data["pixels_equal"] = None if data["uncompared_pages"] else not data["changed_pages"]
        a, b = "".join(before), "".join(after)
        data["text_equal_no_whitespace"] = (a == b) if a and b else None
    data["region_count"] = sum(map(len, areas))
    (out / "summary.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "regions.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["页", "区域", "行距", "上余量", "下余量", "栏内最大空隙", "空隙起点Y",
                         "空隙终点Y", "上余量变化", "下余量变化", "最大空隙变化", "复核提示",
                         "达到行距的空隙（起止Y及高度，磅）", "区域变化像素数", "区域差异框（磅）"])
        for info in data["pages"]:
            for r in info["regions"] or [dict(name="", hints=["未配置区域，未测留白"])]:
                name = r["name"]
                if name.lstrip().startswith(("=", "+", "-", "@")):
                    name = "'" + name
                gaps = "；".join(f"{g['gap_start_y']}-{g['gap_end_y']}（{g['gap_pt']}）"
                                for g in r.get("line_gaps", []))
                writer.writerow([info["page"], name, *(r.get(k) for k in
                                 ("line_pt", "top_pt", "tail_pt", "gap_pt", "gap_start_y", "gap_end_y",
                                  "delta_top_pt", "delta_tail_pt", "delta_gap_pt")), "；".join(r["hints"]),
                                 gaps, r.get("changed_pixels"), r.get("diff_bbox_pt")])
    print(f"已渲染 {len(doc)} 页，测量 {data['region_count']} 个区域，需逐页目视复核。")
    if data["unmeasured_pages"]:
        print("未配置留白测量区域的页码：", data["unmeasured_pages"])
    if old is not None:
        print("两稿 SHA-256 相同，文件重复。" if data["same_file"] else "两稿 SHA-256 不同。")
        print("像素变化页：", data["changed_pages"], "未能对照页：", data["uncompared_pages"])
    for warning in data["warnings"]:
        print(warning)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--regions", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    try:
        regions = json.loads(args.regions.read_text(encoding="utf-8-sig")) if args.regions else {}
        with fitz.open(args.input) as doc:
            areas = validate(regions, doc)
            old = fitz.open(args.baseline) if args.baseline else None
            try:
                args.outdir.mkdir(parents=True, exist_ok=False)
                scan(doc, old, areas, args.outdir)
            finally:
                if old is not None:
                    old.close()
    except (OSError, ValueError, RuntimeError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
