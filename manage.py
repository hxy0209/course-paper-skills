"""Offline per-user installer for the five Course Paper Skills. Python 3.10+."""
import argparse
import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE / "skills"
HOME = Path.home()
TARGET = HOME / ".agents" / "skills"
HISTORY = HOME / ".course-paper-skills" / "backups"
NAMES = ("course-paper-standards", "course-paper-research", "format-course-paper",
         "course-paper-review", "course-paper-workflow")
MANIFEST_SHA = "a707954f4e3f46396f2b03d161651770c57c031272e2b8c2d5d1fe274f0482eb"
FLOW = NAMES[-1]
VERSION = "2.2.0"
RUN_ID = r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}"
DISPLAY = "agents/openai.yaml"
UI_PRODUCTS = b"  - api\n"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def fingerprint(inv):
    return digest(json.dumps(inv, sort_keys=True, separators=(",", ":")).encode())


def lexists(path):
    return os.path.lexists(path)


def regular(path):
    st = path.lstat()
    require(not (stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0)
                 & stat.FILE_ATTRIBUTE_REPARSE_POINT), f"存在符号链接或重解析点，未处理 {path}")
    require(stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode), f"特殊文件 {path}")
    return stat.S_ISDIR(st.st_mode)


def safe_base(folder):
    for path in (folder.parent, folder):
        if lexists(path):
            require(regular(path), f"目录不可用 {path}")


def inventory(folder, caches=True):
    """Paths are always obtained from the filesystem, never replayed from a receipt."""
    if not lexists(folder):
        return None
    require(regular(folder), f"目标不是目录 {folder}")
    result = {}
    def visit(root):
        for p in root.iterdir():
            if regular(p):
                visit(p)
            elif caches and p.parent.name == "__pycache__" and p.suffix == ".pyc":
                continue
            else:
                h = hashlib.sha256()
                with p.open("rb") as f:
                    while buf := f.read(1024 * 256):
                        h.update(buf)
                result[p.relative_to(folder).as_posix()] = h.hexdigest()
    visit(folder)
    return result


def entry_name(folder):
    f = folder / "SKILL.md"
    if not f.is_file():
        return None
    with f.open("r", encoding="utf-8-sig", errors="replace") as src:
        text = src.read(16384)
    front = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, re.S)
    names = re.findall(r"""^name:\s*["']?([\w-]+)["']?[ \t]*(?:#.*)?$""", front[1], re.M) if front else []
    return names[0] if len(names)==1 else None


def output_bytes(src, rel):
    b = src.read_bytes()
    if rel == DISPLAY:
        require(b.count(UI_PRODUCTS) <= 1, "未识别的显示配置")
        b = b.replace(UI_PRODUCTS, b"")
    return b


def load_release():
    raw = (HERE / "manifest.json").read_bytes()
    require(digest(raw) == MANIFEST_SHA, "清单与安装程序不匹配，请重新解压原包。")
    manifest = json.loads(raw)
    files = inventory(PAYLOAD, caches=False)
    require(files == manifest["files"] and len(files) == manifest["file_count"] and fingerprint(files) == manifest["snapshot_sha256"] and manifest["version"] == VERSION,
            "安装包的文件缺失、增加或发生变化，请在全新目录解压后重试。")
    require(set(p.name for p in PAYLOAD.iterdir()) == set(NAMES), "安装包的技能目录不符。")
    for rel, expected in manifest["extras"].items():
        item = HERE / rel
        require(not regular(item) and digest(item.read_bytes()) == expected, f"安装包附加文件发生变化 {rel}")
    local = {}
    for n in NAMES:
        require(entry_name(PAYLOAD/n) == n, f"技能名称错误 {n}")
        local[n] = {k.split("/", 1)[1]: v for k, v in files.items() if k.startswith(n+"/")}
        local[n][DISPLAY] = digest(output_bytes(PAYLOAD/n/DISPLAY, DISPLAY))
        require(local[n][DISPLAY] == manifest["local_ui_sha256"][n], f"界面配置校验失败 {n}")
    print(f"版本 {VERSION} | 网页原件 {len(files)}/{len(files)} | 本地仅适配菜单配置")
    print("用户目录", TARGET)
    return manifest, local


def legacy_roots():
    folders = {HOME/".codex"/"skills"}
    if os.getenv("CODEX_HOME"):
        folders.add(Path(os.environ["CODEX_HOME"])/"skills")
    return folders | {p/"remote-skills" for p in folders}


def check_duplicates():
    # Report older or project copies. Never remove, disable or edit them.
    other = legacy_roots()
    cwd = Path.cwd()
    other.update(p/".agents"/"skills" for p in [cwd, *cwd.parents] if p!=HOME)
    for root in sorted(other | {TARGET}):
        if not root.is_dir():
            continue
        for sub in root.iterdir():
            if sub.name.startswith(".") or sub.name in ("uninstalled","disabled"):
                continue
            if root == TARGET and sub.name in NAMES:
                continue
            try:
                name = entry_name(sub)
            except OSError:
                print("不能读取", sub)
                continue
            if name not in NAMES:
                continue
            if sub.resolve() != (TARGET/name).resolve():
                require(root != TARGET, f"用户目录存在同名副本 {sub}，请核对后再安装。")
                print(f"提醒 发现另一处同名技能 {sub}。未修改。请在 Codex 选择用户目录的版本。")


def plan(manifest, local, replace):
    check_duplicates()
    originals, conflicts = {}, []
    for n in NAMES:
        cur = inventory(TARGET/n)
        if cur == local[n]:
            print("一致", n)
            continue
        originals[n] = cur
        if cur is None:
            print("新增", n)
            continue
        require(entry_name(TARGET/n) == n, f"同名目录的身份不明，保留原目录 {TARGET/n}")
        old = fingerprint(cur) in manifest["previous_snapshots"].get(n, [])
        exact = {k.split("/",1)[1]:v for k,v in manifest["files"].items() if k.startswith(n+"/")}
        if old or cur==exact or n in replace:
            print("备份后更新", n, "已知旧版" if old else "网页原版" if cur==exact else "明确指定的副本")
        else:
            conflicts.append(n)
            print("需核对", n, "与当前安装目标的差异如下")
            for rel in sorted(set(cur) | set(local[n])):
                if cur.get(rel) != local[n].get(rel):
                    print("  ", rel)
    require(not conflicts, "检测到自定义或其他版本，未覆盖。请核对 " + ", ".join(conflicts))
    return originals


def verify(local):
    for n in NAMES:
        cur = inventory(TARGET/n)
        require(cur == local[n], f"未安装或内容不符 {TARGET/n}")
    check_duplicates()
    script = TARGET/FLOW/"scripts"/"resolve_modules.py"
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(script), "--root", str(TARGET)],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=30)
    require(result.returncode==0, result.stderr or result.stdout or "模块定位失败")
    data = json.loads(result.stdout)
    require(set(data["modules"])==set(NAMES[:-1]),"缺少模块")
    for n, info in data["modules"].items():
        require(info["version"] == VERSION and info["status"] == "located"
                and Path(info["entry"]) == (TARGET/n/"SKILL.md").resolve(), f"连接异常 {n}")
    for msg in data["warnings"]:
        print("定位提示", msg)
    for n in NAMES:
        print("通过", n, VERSION, TARGET/n)
    count = sum(len(v) for v in local.values())
    print(f"本地文件 {count}/{count}，入口 5/5，总流程定位 4/4。")
    print("共享规范 SHA-256",local[NAMES[0]]["references/standards.md"])
    print("仅验证文件和模块定位。请在 Codex 中另查实际可见性。")


def receipt(record, status):
    raw = {"release": VERSION, "state": status, "before": record["before"],"after": record["after"]}
    p = record["dir"]/"receipt.json"
    tmp = p.with_suffix(".part")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def transaction(before, after, source, local):
    """Prepare everything first, keep originals outside discovery, recover on ordinary errors."""
    if not before:
        verify(local)
        print("无需重复安装。")
        return
    safe_base(HISTORY)
    HISTORY.mkdir(parents=True, exist_ok=True)
    lock = HISTORY / "busy"
    require(not lexists(lock), f"发现进行中或中断的操作，请先核对 {HISTORY}")
    lock.mkdir()
    try:
        if source != PAYLOAD:
            require(not lexists(source.parent/"reverted.txt"), "该安装记录已经撤销，不能重用。")
        rid = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(4)
        folder = HISTORY / rid
        folder.mkdir()
        work, backup = folder/"prepared", folder/"before"
        work.mkdir()
        backup.mkdir()
        record = dict(dir=folder, before=before, after=after)
        receipt(record,"preparing")
        print("本次备份和记录", folder)
        for n, wanted in after.items():
            if wanted is None:
                continue
            if source == PAYLOAD:
                for rel in wanted:
                    dest = work/n/rel
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    dest.write_bytes(output_bytes(source/n/rel,rel))
            else:
                require(inventory(source/n)==wanted, f"备份已改变 {source/n}")
                shutil.copytree(source/n,work/n,symlinks=True)
            require(inventory(work/n)==wanted, f"准备阶段复核失败 {n}")
        TARGET.mkdir(parents=True,exist_ok=True)
        moved, entered = [], []
        receipt(record, "applying")
        try:
            for n, snap in before.items():
                t = TARGET/n
                require(inventory(t)==snap,f"安装期间目标变化 {t}")
                if snap is not None:
                    t.rename(backup/n)
                    moved.append(n)
                if after[n] is not None:
                    require(not lexists(t),f"发现新文件 {t}")
                    (work/n).rename(t)
                    entered.append(n)
            require(all(inventory(TARGET/n)==after[n] for n in after), "目标复核失败")
            if source == PAYLOAD:
                verify(local)
            receipt(record, "installed" if source==PAYLOAD else "restored")
            if source != PAYLOAD:
                (source.parent/"reverted.txt").write_text(rid+"\n",encoding="ascii")
        except BaseException:
            for n in reversed(entered):
                (TARGET/n).rename(work/n)
            for n in reversed(moved):
                require(not lexists(TARGET/n),f"存在冲突，原件保存在 {backup/n}")
                (backup/n).rename(TARGET/n)
            receipt(record,"rolled_back")
            raise
        if source==PAYLOAD:
            print("安装完成。如需撤销本次变更，使用 manage.py restore", rid)
        else:
            print("已恢复指定安装之前的状态。被替换的版本也已备份。")
    finally:
        lock.rmdir()


def restore(rid, local):
    require(re.fullmatch(RUN_ID,rid), "请仅输入安装时显示的备份编号。")
    safe_base(HISTORY)
    old = HISTORY/rid
    safe_base(old/"before")
    require(not lexists(old/"reverted.txt"), "该安装记录已经撤销，不能重用。")
    f = old/"receipt.json"
    require(not regular(f), "备份记录不正确")
    info=json.loads(f.read_bytes())
    require(info.get("release")==VERSION and info.get("state")=="installed","该记录不是已完成的安装。")
    original, newer = info["before"], info["after"]
    require(isinstance(original,dict) and isinstance(newer,dict) and original and
            set(original)==set(newer) and set(original)<=set(NAMES), "备份范围异常")
    for n in original:
        require(newer[n]==local[n] and inventory(TARGET/n)==newer[n], f"安装后已变更，停止恢复 {n}")
        require(inventory(old/"before"/n)==original[n],f"原备份缺失或已改变 {n}")
        if original[n] is not None:
            require(entry_name(old/"before"/n)==n,f"备份身份不符 {n}")
    transaction(newer, original, old/"before",local)


def doctor():
    print("只读环境清点。没有启动 Word、MathType 或 Origin，也没有安装依赖。")
    print("Python", sys.version.split()[0],sys.executable)
    for pkg in ["PyMuPDF","numpy","lxml","python-docx","olefile","PyYAML"]:
        try:
            value=importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            value="当前解释器未发现"
        print(pkg,value)
    print("Pandoc",shutil.which("pandoc") or "PATH 中未发现")
    roots=legacy_roots() | {TARGET}
    external=[]
    plotters=[]
    for root in roots:
        if root.is_dir():
            for sub in root.iterdir():
                try:
                    name=entry_name(sub)
                    if name=="word-mathtype-docx":
                        external.append(str(sub))
                    elif name=="editaplot":
                        plotters.append(str(sub))
                except OSError:
                    pass
    print("word-mathtype-docx",", ".join(external) or "常见目录未发现，请另核实际安装位置")
    print("editaplot",", ".join(plotters) or "常见目录未发现，请另核完整工具及 runtime 路径")
    print("EditaPlot 单独使用 Windows x64 实体机、64 位 Python 3.11 或 3.12 和本机 Origin。")
    print("当前解释器仅供安装器清点环境。请独立运行 EditaPlot 的 doctor 和 origin-smoke。")
    print("WORD_MATHTYPE_MCP_ROOT","路径存在" if os.getenv("WORD_MATHTYPE_MCP_ROOT")
          and Path(os.environ["WORD_MATHTYPE_MCP_ROOT"]).is_dir() else "未设置或路径不可见，按转换工具实际版本核对")
    if sys.platform == "win32":
        import winreg
        for key in ["Word.Application","Equation.DSMT4","Origin.Application","Origin.ApplicationSI"]:
            bits=[]
            for name,view in [("64",winreg.KEY_WOW64_64KEY),("32",winreg.KEY_WOW64_32KEY)]:
                try:
                    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,key+r"\CLSID",0,winreg.KEY_READ|view) as h:
                        if winreg.QueryValueEx(h, "")[0]:
                            bits.append(name)
                except OSError:
                    pass
            print(key, "已见注册项，视图 " + "/".join(bits) if bits else "未检测到注册项")
    else:
        print("当前不是 Windows，跳过 Word、MathType、Origin 注册表检查。")
    print("以上清点不能证明能调用 Origin 绘图或编辑 MathType 公式。")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="task")
    for task in ["plan","install"]:
        sub.add_parser(task).add_argument("--replace",choices=NAMES,action="append",default=[])
    sub.add_parser("verify")
    sub.add_parser("doctor")
    sub.add_parser("restore").add_argument("backup_id")
    args=parser.parse_args()
    require(sys.version_info >= (3,10), "请用 Python 3.10 或更新版本。")
    if args.task=="doctor":
        doctor()
        return
    for root in (TARGET,HISTORY):
        require(not HERE.is_relative_to(root.resolve()), "请将压缩包解压到用户技能目录和备份目录之外。")
    safe_base(TARGET)
    manifest,local = load_release()
    if args.task=="verify":
        verify(local)
    elif args.task=="restore":
        restore(args.backup_id, local)
    else:
        before=plan(manifest,local,getattr(args,"replace",[]))
        if args.task=="install":
            transaction(before,{n:local[n] for n in before},PAYLOAD,local)
        else:
            print(f"预检完成。拟变更 {len(before)} 项，未写入用户目录。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as e:
        print(f"操作未通过，请按记录核对。{e}",file=sys.stderr)
        sys.exit(1)
