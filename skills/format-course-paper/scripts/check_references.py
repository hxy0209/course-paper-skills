"""Read-only S06 review of numeric citations in inspect_docx.py JSON, including legacy inventories."""
import argparse
import json
import re
from pathlib import Path

CITE = re.compile(r"\[\s*(\d{1,5}(?:\s*[-–—,，、]\s*\d{1,5})*)\s*\]")
ENTRY = re.compile(r"^\s*\[(\d{1,5})\]")
# Exclude only strong non-citation cues. Keep these spans in the report for review.
NONCITE = re.compile(
    r"(?:[∈∉=＝]|(?:区间|范围|数组|向量|矩阵|下标|索引|脚注|公式)(?:为|是|在|内|取|从)?"
    r"|(?:^|[\s，。；：据如见由按从在])式|(?:数组|矩阵|向量)\s*[A-Za-z_][A-Za-z_0-9]*)\s*$")
LINK = re.compile(r"\s*(?:[、，,和及与或至\-–—])?\s*")
PREDICATE = re.compile(r"\s*(?:中|所|的|分(?:别|析)|均|也|已|指出|提出|表明|说明|给出|采用|证明|"
                       r"报道|研究|认为|介绍|展示|讨论|描述|发现|使用|建立|设计|比较|证实|验证|提供)")
AUTHOR = re.compile(r"(?:[A-Z][A-Za-z'’\-]+|[\u4e00-\u9fff]{1,4})\s*(?P<suffix>等人*|et al\.)$")
SUPPORT = re.compile(r"(?:研究|论断|方法|模型|方案|结论|结果|工作|报道|实验|理论|技术|算法|系统|数据|观点|机制|性能|现象|分析|规律)(?:\s*[A-Z])?$")


def formatting(runs, start, end):
    """Require full, unambiguous run coverage. Missing XML attributes never imply baseline."""
    cursor = start
    align, sizes = set(), set()
    for run in runs:
        a, b = run["start"], run["end"]
        if b <= start or a >= end or a == b:
            continue
        if max(start, a) != cursor:
            return "unknown", None
        cursor = min(b, end)
        align.add(run.get("valign"))
        sizes.add(run.get("size_half_pt"))
    if cursor != end or not align:
        return "unknown", None
    known = align & {"baseline", "superscript", "subscript"}
    valign = next(iter(known)) if len(align) == 1 and known else "unknown"
    if len(known) > 1:
        valign = "mixed"
    valid = {s for s in sizes if type(s) is int and s > 0}
    size = next(iter(valid)) if len(sizes) == 1 and valid else None
    if len(valid) > 1:
        size = "mixed"
    return valign, size


def parse_numbers(body, issues):
    numbers = []
    for chunk in re.split("[,，、]", body):
        vals = list(map(int, re.split("[-–—]", chunk)))
        if len(vals) == 1:
            numbers.extend(vals)
        elif len(vals) == 2 and 0 < vals[1] - vals[0] <= 1000:
            numbers.extend(range(vals[0], vals[1] + 1))
            if vals[1] - vals[0] == 1:
                issues.append("区间仅含两篇，复核连续三篇及以上才合写的约定")
        else:
            issues.append("区间异常或过长，需人工确认 " + chunk)
    if len(numbers) != len(set(numbers)):
        issues.append("同一括号内编号重复或区间重叠")
    if 0 in numbers:
        issues.append("含编号 0，复核是否为区间或索引")
    return numbers


def check_alignment(actual, expected, label, issues, review):
    if actual == "unknown":
        review.append(label + "的上下标属性待人工确认")
    elif actual != expected:
        target = "平排" if expected == "baseline" else "整体上标"
        issues.append(f"{label}应{target}，检测到 {actual}")


def body_candidates(row, warnings, skipped):
    text = row["text"]
    runs = row.get("runs") or []
    previous = None
    anchor = None
    for match in CITE.finditer(text):
        start, end = match.span()
        left = text[:start].rstrip()
        right = text[end:]
        align, size = formatting(runs, start, end)
        hit = dict(p=row["p"], table=row.get("table", False), text=match[0],
                   context=text[max(0, start-18):end+10], start=start, end=end,
                   valign=align, size_half_pt=size)
        # Do not discard e.g. 方法A[1] or a named table row just because it ends in a letter.
        index = (re.search(r"(?<![A-Za-z])[A-Za-z_]$", left)
                 and not (align == "superscript" or row.get("table") or SUPPORT.search(left)))
        if (NONCITE.search(left) or index or re.match(r"0(?:\D|$)", match[1])) and not left.endswith("文献"):
            skipped.append(dict(hit, reason="疑似区间、索引、公式或脚注，待人工排除或恢复"))
            previous = anchor = None
            continue

        issues, review = [], []
        numbers = parse_numbers(match[1], issues)
        link = text[previous:start] if previous is not None else None
        explicit = left.endswith("文献")
        if explicit:
            anchor = len(left) - 2
        elif link is None or not LINK.fullmatch(link):
            anchor = None
        author = AUTHOR.search(left)
        if left.endswith(("相等", "不等", "均等", "对等", "平等")):
            author = None
        kind = "uncertain"
        size_status = "not_applicable"
        if anchor is not None:
            kind = "narrative"
            if left.endswith("参考文献"):
                if PREDICATE.match(right) or re.match(r"\s*[、，,和及与]\s*\[", right):
                    issues.append("叙述性指称宜用“文献”，保留书目标题及普通表述")
                else:
                    review.append("待人工区分叙述性“文献”与泛指书目或动词“参考”")
            if len(numbers) > 1:
                issues.append("并列叙述应逐号加方括号、用顿号连接，分别陈述时保留对应关系")
            if not explicit:
                if link != "、":
                    issues.append("复核同一叙述中的并列引文是否用顿号分隔")
                if link.strip():
                    check_alignment(formatting(runs, previous, start)[0], "baseline", "连接文字", issues, review)
            else:
                check_alignment(formatting(runs, anchor, anchor+2)[0], "baseline", "“文献”", issues, review)
            check_alignment(align, "baseline", "叙述性编号及方括号", issues, review)
            body_size = formatting(runs, anchor, anchor+2)[1]
            if size == "mixed" or body_size == "mixed" or (size and body_size and size != body_size):
                size_status = "mismatch"
                issues.append("叙述性编号及方括号与“文献”字号不一致")
            elif size is None or body_size is None:
                size_status = "unknown"
                review.append("叙述性编号与正文同字号待人工确认")
            else:
                size_status = "match"
        else:
            # Classify from language, independently of the run's current vertical alignment.
            stem = left.rstrip("。！？；，,.;:：!?").rstrip()
            after_punct = stem != left and not (author and author["suffix"] == "et al.")
            possible_name = re.search(r"[A-Z][a-z'’\-]+$", left) and PREDICATE.match(right)
            if author:
                review.append("待核原文作者人数、首位作者姓氏与引文身份，单一作者不用“等人”")
                suffix = author["suffix"]
                if suffix == "等":
                    review.append("如确为多作者署名，核对“等”后是否漏“人”")
                elif suffix.startswith("等人人"):
                    issues.append("作者后疑似重复“人”")
                elif suffix == "et al." and re.search(r"[\u4e00-\u9fff]", text):
                    review.append("中文正文多作者署名复核“等人”写法，保留英文书目")
                check_alignment(formatting(runs, author.start(), len(left))[0],
                                "baseline", "作者及署名文字", issues, review)
            elif possible_name:
                review.append("待核作者人数及署名，单一作者不用“等人”")
            if (author or possible_name or SUPPORT.search(stem) or (row.get("table") and stem)
                    or (stem and not stem.endswith(("见", "参照", "参考", "根据", "详载于"))
                        and re.match(r"\s*[。！？；.?!]", right))):
                kind = "support"
                check_alignment(align, "superscript", "说明性编号及方括号", issues, review)
                if after_punct:
                    issues.append("说明性引文疑在标点之后")
                ranges = re.sub(r"\s*[-–—]\s*", "-", match[1])
                if re.sub(r"\s*[,，、]\s*", ", ", ranges) != match[0][1:-1]:
                    issues.append("说明性组合引文复核英文逗号加一个空格及半角短横线")
            else:
                review.append("待人工确认是否为引文及其句法作用，再核对编号格式")
        if kind != "uncertain" and start != len(left):
            issues.append("引文与前词之间有空白，复核间距和断行")
        if align in ("superscript", "mixed"):
            hit["preservation"] = "如属受保护上标，保持原号、组合与格式，提示仅供复核"
        for issue in issues:
            warnings.append([row["p"], f"{match[0]}（字符偏移 {start}）{issue}"])
        yield dict(hit, kind=kind, numbers=numbers, size_status=size_status, issues=issues, review=review)
        previous = end


def check(doc, head=None, end=None):
    rows = doc["paragraphs"]
    if head is None:
        found = [p["p"] for p in rows if re.fullmatch(r"(参考文献|References)[:：]?", re.sub(r"\s+", "", p["text"]), re.I)]
        if len(found) != 1:
            raise ValueError("找不到唯一文献标题，请用 --head 指定文献标题的段落序号")
        head = found[0]
    if head not in [r["p"] for r in rows] or (end is not None and not head < end <= len(rows)+1):
        raise ValueError("段落范围无效，--end 是第一个不属于书目的段号")
    items, hits, skipped, warnings, order = [], [], [], [], {}
    for r in rows:
        text = r["text"]
        if r["p"] == head or (end is not None and r["p"] >= end):
            continue
        if r["p"] > head:
            m = ENTRY.match(text)
            if m:
                items.append({"number": int(m[1]), "p": r["p"], "title_hint": text[m.end():][:90]})
                if r.get("tabs") != 1:
                    warnings.append([r["p"], "复核编号后的制表位"])
            elif text.strip():
                warnings.append([r["p"], "末表含未识别段落，复核附录边界或自动编号"])
            continue
        for hit in body_candidates(r, warnings, skipped):
            for n in hit["numbers"]:
                order.setdefault(n, None)
            hits.append(hit)
    seq = [i["number"] for i in items]
    if not items:
        warnings.append([head, "未识别到普通文本书目"])
    if seq != list(range(1, len(seq)+1)):
        warnings.append([head, "条目不从1连续或重复"])
    if list(order) != list(range(1, len(order)+1)):
        warnings.append([head, "首次出现顺序需核对"])
    if doc.get("endnote_fields"):
        warnings.append([head, "检测到 EndNote 域，定稿前复核"])
    return dict(items=items, hits=hits, skipped=skipped, first_seen=list(order), missing=sorted(set(order)-set(seq)),
                uncited=sorted(set(seq)-set(order)), warnings=warnings,
                scope="S06 只读初筛主文档书目前数字方括号，含表格。按本课例外复核。"
                      "hits 含语境未定候选，skipped 不计入编号统计。issues 汇入 warnings，review 为待人工项。"
                      "字符偏移从 0 开始，end 不含。字号单位为半磅。旧报告或属性缺失时不推断平排。"
                      "须核实阅读顺序、句法、作者身份、受保护上标、漏引、断行和 Word 实际显示。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inventory", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--head", type=int)
    p.add_argument("--end", type=int)
    a = p.parse_args()
    result = check(json.loads(a.inventory.read_text(encoding="utf-8-sig")), a.head, a.end)
    with a.output.open("x", encoding="utf-8") as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
    print({k: len(result[k]) for k in ("items", "hits", "missing", "uncited", "warnings")})
    raise SystemExit(int(bool(result["warnings"] or result["missing"] or result["uncited"])))
