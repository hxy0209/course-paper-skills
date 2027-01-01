"""Create a read-only inventory of explicitly selected PDF files. Does not infer reading progress."""
import argparse
import hashlib
import json
from pathlib import Path

import fitz  # PyMuPDF


def inventory(paths):
    seen = {}
    rows = []
    for index, name in enumerate(paths, 1):
        row = {"file_no": index, "file": name.name}
        rows.append(row)
        try:
            h = hashlib.sha256()
            with name.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            key = h.hexdigest()
            row["sha256"] = key
            if key in seen:
                row["byte_identical_to_file_no"] = seen[key]
            with fitz.open(str(name)) as doc:
                if not doc.is_pdf:
                    row["error"] = "非 PDF 文件"
                    continue
                if doc.needs_pass:
                    row["error"] = "无法读取受保护的文档"
                    continue
                row["pages"] = len(doc)
                row["sparse_text_pages"] = []
                row["extraction_errors"] = []
                for page in range(len(doc)):
                    try:
                        text = doc[page].get_text("text")
                        if len("".join(text.split())) < 100:
                            row["sparse_text_pages"].append(page+1)
                    except Exception as exc:
                        row["extraction_errors"].append({"page":page+1,"error":type(exc).__name__})
                if not len(doc):
                    row["error"] = "无页面"
                else:
                    seen.setdefault(key, index)
        except Exception as exc:
            row["error"] = type(exc).__name__
    return {"files": rows,
            "note": "页码从1起。少于100个非空白字符的页面优先看原图。相同文件按字节识别，同文不同版须人工核对。清单不证明已精读、原文完整或证据有效。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".json":
        parser.error("输出须为新的 JSON 文件")
    if args.output.exists():
        parser.error("清单已有同名文件，请换名")
    report = inventory(args.inputs)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    errors = sum(1 for row in report["files"] if row.get("error") or row.get("extraction_errors"))
    print(f'{len(args.inputs)} files, {errors} with access or extraction errors. Review pages manually.')
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
