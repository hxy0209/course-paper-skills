#!/usr/bin/env python3
"""Compare tagged Markdown displays. Exit 0 for no alerts, 1 for review, 2 for bad input."""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TAG = re.compile(r"(?<!\\)\\tag\s*\{\s*([1-9][0-9]*)\s*\}")
ANY_TAG = re.compile(r"(?<!\\)\\tag\b")


def prose(path, issues):
    lines, fence = [], ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
        elif start := re.match(r" {0,3}(\x60{3,}|~{3,})", line):
            fence = start[1]
        else:
            lines.append(line)
            continue
        lines.append("")
    if fence:
        issues.append(f"{path}: unclosed code fence")
    return re.sub(r"(?<![\x60\\])(\x60+)(?!\x60).*?(?<!\x60)\1(?!\x60)",
                  lambda m: "\n" * m[0].count("\n"), "\n".join(lines), flags=re.S)


def sources(body, labels, issues, location):
    if len(labels) == 1:
        rows = [body]
    else:
        outer = re.fullmatch(r"\s*\\begin\{(aligned|align\*?|gathered|gather\*?)\}"
                             r"(.*?)\\end\{\1\}\s*", body, re.S)
        rows = re.split(r"\\\\\*?(?:\[[^\]]*\])?", outer[2] if outer else body)
        rows = [row for row in rows if row.strip()]
        if len(rows) != len(labels) or any(len(TAG.findall(row)) != 1 for row in rows):
            issues.append(f"{location}: cannot isolate multiple tags {labels}")
            return [""] * len(labels)
    result = [TAG.sub("", row).strip() for row in rows]
    if not all(result):
        issues.append(f"{location}: empty equation")
    return result


def extract(path, issues):
    text = prose(path, issues)
    marks = [m.start() for m in re.finditer(r"\\\\|\\\$|\$\$", text) if m[0] == "$$"]
    if len(marks) % 2:
        issues.append(f"{path}: unpaired $$")
    numbers, formulas, end = [], {}, 0
    for a, b in zip(marks[::2], marks[1::2]):
        location = f"{path}:{text.count(chr(10), 0, a) + 1}"
        if ANY_TAG.search(text[end:a]):
            issues.append(f"{location}: preceding tag outside $$")
        end = b + 2
        body = re.sub(r"(?<!\\)%[^\n]*", "", text[a + 2:b])
        labels = list(map(int, TAG.findall(body)))
        if len(labels) != len(ANY_TAG.findall(body)):
            issues.append(f"{location}: unsupported tag")
        if not labels:
            issues.append(f"{location}: unnumbered display")
            continue
        numbers.extend(labels)
        for n, src in zip(labels, sources(body, labels, issues, location)):
            if n in formulas:
                issues.append(f"{location}: duplicate tag {n}")
                src = ""
            formulas[n] = src
    if ANY_TAG.search(text[end:]):
        issues.append(f"{path}: tag outside paired $$")
    if not numbers:
        issues.append(f"{path}: no numbered displays")
    return numbers, formulas


def mapping(path, old, new):
    pairs = set()
    if not path:
        return pairs
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != ["old", "new"]:
            raise ValueError("expected CSV header old,new")
        for row in reader:
            if len(row) != 2 or not all(re.fullmatch(r"[1-9][0-9]*", v.strip()) for v in row):
                raise ValueError(f"invalid CSV row {reader.line_num}")
            a, b = map(int, row)
            if a not in old or b not in new or (a, b) in pairs:
                raise ValueError(f"missing tag or duplicate mapping at row {reader.line_num}: {a},{b}")
            pairs.add((a, b))
    if not pairs:
        raise ValueError("empty mapping")
    return pairs


def unique(formulas):
    index = defaultdict(list)
    for k, src in formulas.items():
        if src:
            index[src].append(k)
    return {src: ids[0] for src, ids in index.items() if len(ids) == 1}


def compare(args, out):
    issues = out["issues"]
    out["before"], old = extract(args.before, issues)
    out["after"], new = extract(args.after, issues)
    pairs = mapping(args.map, old, new)
    left, right = Counter(a for a, b in pairs), Counter(b for a, b in pairs)
    split = {(a, b) for a, b in pairs if left[a] > 1 or right[b] > 1}
    # Reserve explicit edges first. Match unique exact sources before reusing numbers.
    oi, ni = unique(old), unique(new)
    for src in oi.keys() & ni.keys():
        a, b = oi[src], ni[src]
        if a not in left and b not in right:
            pairs.add((a, b))
        elif (a, b) not in pairs:
            issues.append(f"mapping conflicts with exact source {a}->{b}")
    rest_old = old.keys() - {a for a, b in pairs}
    rest_new = new.keys() - {b for a, b in pairs}
    shared = rest_old & rest_new
    pairs.update((n, n) for n in shared)
    simple = sorted(pairs - split)
    out.update(added=sorted(rest_new - shared), missing=sorted(rest_old - shared),
               renumbered=[(a, b) for a, b in simple if a != b],
               changed=[(a, b) for a, b in simple if old[a] and new[b] and old[a] != new[b]],
               split_merge=sorted(split))
    issues.sort()
    return int(any(out[k] for k in ("issues", "missing", "renumbered", "changed", "split_merge")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--map", type=Path, help="UTF-8 CSV with old,new header")
    out = {"issues": []}
    try:
        status = compare(parser.parse_args(), out)
    except (OSError, ValueError, csv.Error) as exc:
        out["error"] = str(exc)
        status = 2
    print(json.dumps(out, ensure_ascii=True, indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
