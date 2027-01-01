#!/usr/bin/env python3
"""只读清点项目记录中的 files。退出码 0 无硬冲突，1 有冲突，2 输入不可用。"""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path


CURRENT = {"docx", "pdf", "report"}


def load_profile(path):
    text = path.read_text(encoding="utf-8-sig")
    try:
        profile = json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError:
            raise ValueError("输入不是有效 JSON。读取 YAML 需安装 PyYAML。") from None
        try:
            profile = yaml.safe_load(text)
        except yaml.YAMLError:
            raise ValueError("项目记录无法按 JSON 或安全 YAML 解析。") from None
    if not isinstance(profile, dict) or not isinstance(profile.get("files", []), list):
        raise ValueError("项目记录应为对象，files 应为列表。")
    return profile


def project_file(root, name):
    # 在不同系统上都拒绝绝对路径、盘符、网络地址和父级跳转。
    rel = Path(name.replace("\\", "/"))
    if not rel.parts or rel.anchor or ":" in name or ".." in rel.parts:
        raise ValueError("需要项目内相对路径")
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ValueError("路径指向项目目录之外")
    if not path.is_file():
        raise ValueError("文件缺失或不是普通文件")
    return path


def measure(path):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def version_label(value):
    if type(value) not in (str, int, float):
        return None
    label = str(value).strip()
    unknown = {"", "?", "unknown", "未知", "待定", "待核实", "待确认", "未验证"}
    return None if label.lower() in unknown else label


def check(profile, root, result):
    errors, warnings = result["errors"], result["warnings"]
    bindings = {}
    copies = defaultdict(list)
    current = defaultdict(set)
    versions = set()
    if not profile.get("files"):
        warnings.append("没有列出文件，本次未核对任何材料。")

    for number, item in enumerate(profile.get("files", []), 1):
        if not isinstance(item, dict) or not all(
            isinstance(item.get(k), str) and item[k].strip() for k in ("role", "path")
        ):
            errors.append(f"第 {number} 项需要非空的 role 和 path 字符串。")
            continue

        role, name = item["role"].strip().lower(), item["path"]
        version = version_label(item.get("version"))
        row = dict(role=role, path=name, version=version, bytes=None, sha256=None)
        result["files"].append(row)
        if not version:
            warnings.append(f"{name} 的版本未知。")
        elif role in CURRENT:
            versions.add(version)

        try:
            path = project_file(root, name)
            size, actual = measure(path)
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(f"{name} 无法核对，{exc}。")
            continue
        row.update(bytes=size, sha256=actual)
        if not size:
            errors.append(f"{name} 是空文件。")

        expected = item.get("sha256")
        if isinstance(expected, str):
            expected = expected.strip().lower()
        if expected in (None, ""):
            warnings.append(f"{name} 未锁定 SHA-256，仅提供实测值。")
        elif not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
            errors.append(f"{name} 的 SHA-256 格式无效。")
        elif expected != actual:
            errors.append(f"{name} 的 SHA-256 与记录不一致。")

        if path in bindings:
            old_role, old_version = bindings[path]
            if old_role != role or (old_version and version and old_version != version):
                errors.append(f"{name} 的路径被登记为不同角色或版本。")
            else:
                bindings[path] = (role, old_version or version)
                warnings.append(f"{name} 重复登记。")
        else:
            bindings[path] = (role, version)
            if size:
                copies[actual].append(name)
        if role in CURRENT:
            current[role].add(actual)

    for names in copies.values():
        if len(names) > 1:
            warnings.append("以下文件内容相同，可能是改名副本：" + "、".join(names))
    for role, digests in current.items():
        if len(digests) > 1:
            errors.append(f"当前 {role} 有多个内容不同的候选文件，需明确所用稿件。")
    revision = profile.get("revision")
    target = version_label(revision.get("output_version")) if isinstance(revision, dict) else None
    if target:
        versions.add(target)
    if len(versions) > 1:
        errors.append("当前交付版本不一致：" + "、".join(sorted(versions)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path, help="项目记录，支持 JSON 或 YAML")
    parser.add_argument("--root", type=Path, help="材料根目录，默认为记录所在目录")
    args = parser.parse_args()
    result = {
        "scope": "仅核对已列文件的字节与登记信息，不代表内容验收、授权或准予提交。",
        "files": [], "errors": [], "warnings": [],
    }
    try:
        root = (args.root or args.profile.parent).resolve(strict=True)
        if not root.is_dir() or not args.profile.is_file():
            raise ValueError("请指定有效的材料目录和项目记录文件。")
        check(load_profile(args.profile), root, result)
        code = 1 if result["errors"] else 0
    except (OSError, RuntimeError, ValueError) as exc:
        result["errors"].append(str(exc))
        code = 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
