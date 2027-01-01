"""Check additive rubric arithmetic. JSON on stdin or file. Does not assign grades."""
import argparse
from decimal import Decimal as D, ROUND_HALF_UP
import json
from pathlib import Path
import sys


def number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, D)):
        raise ValueError(f"{label} must be a JSON number")
    n = D(value)
    if not n.is_finite() or abs(n) > 10**9 or n.as_tuple().exponent < -9:
        raise ValueError(f"{label} invalid number or precision")
    return n


def show(n):
    return format(n.normalize(), "f")


def percent(n, maximum):
    return format((100*n/maximum).quantize(D("0.01"), rounding=ROUND_HALF_UP), "f")


def text(value, key):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be nonempty text")
    return value.strip()


def calculate(rubric):
    if not isinstance(rubric, dict) or not isinstance(rubric.get("rows"), list) or not rubric["rows"]:
        raise ValueError("expected a non-empty rows array")
    title = text(rubric.get("label"), "label")
    maximum = number(rubric.get("maximum"), "maximum")
    names, pending = set(), []
    earned = assessed = total = D(0)
    for row in rubric["rows"]:
        if not isinstance(row, dict) or "score" not in row:
            raise ValueError("each row needs score, use null for unverified criteria")
        name = text(row.get("name"), "name")
        if name in names:
            raise ValueError("duplicate name: "+name)
        names.add(name)
        text(row.get("basis"), name+" basis")
        value = number(row.get("max"), name+" max")
        if value <= 0:
            raise ValueError("each maximum must be positive")
        total += value
        if row["score"] is None:
            pending.append(name)
            continue
        score = number(row["score"], name+" score")
        if not 0 <= score <= value:
            raise ValueError("score outside bounds: "+name)
        earned += score
        assessed += value
    if maximum != total:
        raise ValueError("sum of row maxima differs from stated maximum")
    left = maximum-assessed
    result = dict(label=title, assessed_earned=show(earned) if assessed else None,
                  assessed_max=show(assessed), maximum=show(maximum), pending_max=show(left),
                  pending_rows=pending, coverage_pct=percent(assessed, maximum),
                  status="unavailable" if not assessed else "partial" if left else "complete",
                  additive_percent=percent(earned, maximum) if not left else None,
                  range_pct=[percent(earned, maximum),percent(earned+left, maximum)] if left and assessed else None,
                  note="仅核对加总。未含封顶、否决条件和提交判断。")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="JSON path, or - for stdin")
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read() if args.input=="-" else Path(args.input).read_bytes()
        obj = json.loads(data.decode("utf-8-sig"), parse_float=D)
        result = calculate(obj)
    except (OSError, ValueError, ArithmeticError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
