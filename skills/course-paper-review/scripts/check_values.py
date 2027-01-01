"""只读对照稿中值与人工独立复算值。只比较绝对差，不计算相对百分比。"""
import argparse
import csv
from decimal import Decimal, DecimalException, Inexact, localcontext
import json
import re


HEADER = "id,location,reported,recomputed,unit,recomputed_unit,scope_ok,abs_tol,tol_reason,evidence"
FIELDS = HEADER.split(",")


def number(row, key):
    text = row[key].replace("−", "-")
    if not text:
        return None
    try:
        value = Decimal(text)
    except DecimalException:
        raise ValueError(f"{row['id']} 的 {key} 不是十进制数") from None
    if "_" in text or not value.is_finite():
        raise ValueError(f"{row['id']} 的 {key} 须为有限十进制数")
    return value


def difference_unit(unit):
    if unit in {"%", "％"}:
        return "百分点"
    if re.fullmatch(r"dB[A-Za-zµμΩ]+(?:/.*)?", unit):
        return "dB"
    return unit


def compare(row):
    reported = number(row, "reported")
    recomputed = number(row, "recomputed")
    tolerance = number(row, "abs_tol")
    if tolerance is not None and tolerance < 0:
        raise ValueError(f"{row['id']} 的 abs_tol 不能为负")
    if row["scope_ok"] not in {"yes", "no", ""}:
        raise ValueError(f"{row['id']} 的 scope_ok 只能填 yes、no 或留空")

    reasons = [f"缺少 {key}" for key in FIELDS if not row[key]]
    if row["scope_ok"] == "no":
        reasons.append("单位、工况或评价口径未确认一致")
    if row["unit"] and row["recomputed_unit"] and row["unit"] != row["recomputed_unit"]:
        reasons.append("单位不一致，须先核实换算")
    if reasons:
        return dict(row, status="unverified", reasons=reasons, abs_diff=None, diff_unit=None)

    # 用原值相减。超出可精确表示的范围时拒绝给出舍入后的边界判断。
    with localcontext() as context:
        context.prec = csv.field_size_limit()
        context.traps[Inexact] = True
        try:
            diff = (reported - recomputed).copy_abs()
        except DecimalException:
            raise ValueError(f"{row['id']} 的绝对差超出可精确计算的范围") from None
    status = "within_tolerance" if diff <= tolerance else "exceeds_tolerance"
    return dict(row, status=status, reasons=[], abs_diff=str(diff), diff_unit=difference_unit(row["unit"]))


def check(stream):
    reader = csv.reader(stream, strict=True)
    header = next(reader, [])
    if sorted(header) != sorted(FIELDS):
        raise ValueError(f"表头须包含以下各列且不重复：{HEADER}")
    seen, rows = set(), []
    counts = dict(within_tolerance=0, exceeds_tolerance=0, unverified=0)
    for cells in reader:
        if not cells:
            continue
        if len(cells) != len(header):
            raise ValueError(f"第 {reader.line_num} 行列数不符，缺值请留空并保留逗号")
        row = dict(zip(header, (cell.strip() for cell in cells)))
        if not row["id"] or row["id"] in seen:
            raise ValueError(f"第 {reader.line_num} 行 id 为空或重复")
        seen.add(row["id"])
        result = compare(row)
        rows.append(result)
        counts[result["status"]] += 1
    if not rows:
        raise ValueError("CSV 中没有核对项")
    return dict(total=len(rows), counts=counts, rows=rows,
                note="仅提示输入值的绝对差是否在所列容差内。复算独立性、口径和依据须人工核实，不作提交判断。")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"表头\n{HEADER}\n\n"
        "scope_ok 填 yes、no 或留空。仅当单位、工况和评价口径核实一致时填 yes。\n"
        "abs_tol 与绝对差同单位，% 用百分点，dBm、dBW 用 dB。缺值留空。")
    parser.add_argument("input", help="UTF-8 CSV 文件路径，或用 - 读标准输入")
    args = parser.parse_args()
    try:
        with open(0 if args.input == "-" else args.input, encoding="utf-8-sig", newline="") as stream:
            result = check(stream)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
