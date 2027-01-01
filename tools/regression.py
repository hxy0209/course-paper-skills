"""Offline regression suite. Python 3.10+. Optional graphics checks require --assets."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-I", "-B", "-X", "utf8"]


def run_suite(home, assets):
    passed = []
    env = dict(os.environ, USERPROFILE=str(home), HOME=str(home), CODEX_HOME=str(home/".codex"))
    def check(label, *args, expected=0, contains=""):
        p = subprocess.run([*PY, *args], env=env, cwd=home, capture_output=True,
                           encoding="utf-8", timeout=90)
        if p.returncode != expected or contains not in p.stdout + p.stderr:
            raise RuntimeError(f"{label} ({p.returncode}): {p.stdout} {p.stderr}")
        passed.append(label)
        return p.stdout

    check("isolated home", "-c", "from pathlib import Path; print(Path.home())", contains=str(home))
    manage = ROOT / "manage.py"
    check("fresh plan", manage, "plan", contains="拟变更 5")
    check("fresh install", manage, "install", contains="入口 5/5")
    check("verify", manage, "verify", contains="总流程定位 4/4")
    check("idempotence", manage, "install", contains="无需重复安装")
    skills = home / ".agents" / "skills"
    checker = skills / "course-paper-workflow/scripts/check_figures.py"
    for name, script in [("smoke", "recompute.py"), ("simulation", "simulate.py")]:
        folder = home / name
        shutil.copytree(ROOT/name, folder)
        check(name+" data", folder/script, "--check")
        index = folder/"figure-index.json"
        check(name+" inventory", checker, index)
        check(name+" rejects incomplete return", checker, index, "--returned", expected=1)
    if assets:
        import docx
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        import pymupdf as pdf
        test = home / "probe.docx"
        document = docx.Document()
        document.add_paragraph("Example")
        document.save(test)
        script = skills / "format-course-paper/scripts/check_assets.py"
        regions = home/"regions.json"
        regions.write_text('[{"page":1,"rect":[20,20,100,100]}]', encoding="utf8")
        with pdf.open() as sample:
            sample.new_page().draw_line((21,21),(90,90))
            sample.save(home/"probe.pdf")
        check("vector probe", script, test, home/"qa", "--pdf", home/"probe.pdf",
              "--regions", regions, contains="NO_FLAGS")
        if not (home/"qa/region-001-8x.png").is_file():
            raise RuntimeError("missing 8x")
        document.paragraphs[0]._p.append(parse_xml(f'<w:hyperlink {nsdecls("w")} w:anchor="absent"/>'))
        document.save(test)
        check("bad anchor", script, test, home/"bad", expected=1, contains="REVIEW")
        report = json.loads((home/"bad/audit.json").read_bytes())
        if "missing bookmark: absent" not in report["flags"]:
            raise RuntimeError("expected missing bookmark")
    receipt = next((home/".course-paper-skills/backups").glob("*/receipt.json"))
    entry = skills/"format-course-paper/SKILL.md"
    original = entry.read_bytes()
    entry.write_bytes(original + b"\ncustom\n")
    check("customization protected", manage, "install", expected=1, contains="未覆盖")
    if not entry.read_bytes().endswith(b"custom\n"):
        raise RuntimeError("user edit lost")
    entry.write_bytes(original)
    check("restore", manage, "restore", receipt.parent.name, contains="已恢复")
    check("post restore", manage, "plan", contains="拟变更 5")
    print(json.dumps({"count": len(passed), "passed": passed}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", action="store_true")
    args = parser.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="paper-test-")).resolve()
    print("Isolated test directory:", tmp)
    run_suite(tmp, args.assets)
