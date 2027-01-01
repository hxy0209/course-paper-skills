"""Locate the course standard and selected V2 skills by frontmatter. Read-only; never executes them."""
import argparse
import json
from pathlib import Path
import re

COMMON = "course-paper-standards"
TARGETS = {
    "research": "course-paper-research",
    "format": "format-course-paper",
    "review": "course-paper-review",
}
# Paths are relative to the selected module, never to a specific installation.
GUIDES = {
    COMMON: ("references/standards.md", "references/figures.md", "assets/course-profile.yaml"),
    TARGETS["research"]: ("references/reading.md", "references/writing.md", "references/verification.md"),
    TARGETS["format"]: ("references/template.md", "references/math.md", "references/references.md",
                        "references/revision.md", "references/quality.md", "references/origin.md"),
    TARGETS["review"]: ("references/academic.md", "references/calculation.md",
                        "references/layout-defense.md", "references/assessment.md"),
}


def identify(path):
    """Read only the simple name scalar used by these skills, never a description or a path alias."""
    with path.open(encoding="utf-8-sig") as src:
        head = src.read(16384)
    header = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", head, re.S)
    if header:
        names = re.findall(r"""^name:[ \t]*(["']?)([A-Za-z0-9-]+)\1[ \t]*(?:#.*)?$""",
                           header[1], re.M)
        if len(names) == 1:
            return names[0][1]
    return None


def version(title_file):
    with title_file.open(encoding="utf-8-sig") as src:
        heading = re.search(r"^#[ \t]+.*?\b[Vv](\d+\.\d+(?:\.\d+)?)\b", src.read(16384), re.M)
    return heading[1] if heading else None


def resolve(roots, roles):
    names = [COMMON] + list(dict.fromkeys(TARGETS[role] for role in roles))
    found = {name: set() for name in names}
    warnings = []
    for root in roots:
        if not root.is_dir():
            warnings.append(f"Missing skill root: {root}")
            continue
        for entry in root.iterdir():
            if entry.name.startswith(".") or entry.name in ("uninstalled", "disabled"):
                continue
            candidate = entry / "SKILL.md"
            try:
                if candidate.is_file():
                    name = identify(candidate)
                    if name in found:
                        found[name].add(candidate.resolve())
            except (OSError, UnicodeError):
                warnings.append(f"Unreadable skill entry: {entry.name}")
    results = {}
    for name, paths in found.items():
        if len(paths) != 1:
            results[name] = dict(status="ambiguous" if paths else "missing",
                                 candidates=sorted(map(str, paths)))
            continue
        path = next(iter(paths))
        package = path.parent
        absent = [f for f in GUIDES[name] if not (package/f).is_file()]
        title = package/"references/standards.md" if name == COMMON else path
        try:
            v = version(title)
        except (OSError, UnicodeError):
            v = None
        state = "incomplete" if absent else "located" if v and v.startswith("2.") else "check_version"
        results[name] = dict(status=state, entry=str(path), version=v, missing_resources=absent)
    return {"modules": results, "warnings": warnings,
            "scope": "Presence and V2 headings only. Read the selected instructions. No task was executed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", type=Path, help="parent containing enabled skill directories")
    parser.add_argument("--role", choices=tuple(TARGETS), action="append", help="repeat to select multiple roles")
    args = parser.parse_args()
    try:
        result = resolve(args.root or [Path(__file__).resolve().parents[2]], args.role or list(TARGETS))
    except OSError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(any(r["status"] != "located" for r in result["modules"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
