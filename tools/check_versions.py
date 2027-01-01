"""Read-only release audit. No network unless --online. Does not run installed skills."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

BASE = Path(__file__).resolve().parents[1]
UPSTREAMS = {
    'editaplot': ('hang-jin/editaplot', '3ecf98224454342c7e4951ac031c6acc1d58852d'),
    'word-mathtype-docx': ('Sun-Lebs-For-DeepOM/word-mathtype-docx', '0998f70abaa95efd734b47f1e3a35156619dbf0b'),
}
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def release(v):
    m = re.fullmatch(r'[vV]?(\d+)\.(\d+)\.(\d+)', v)
    return tuple(map(int, m.groups())) if m else None
def inventory(folder):
    return {p.relative_to(folder).as_posix():digest(p) for p in folder.rglob('*')
            if p.is_file() and '__pycache__' not in p.parts and '.git' not in p.parts and p.suffix!='.pyc'}
def git(args):
    try:
        p = subprocess.run(['git', *args], timeout=20, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8',
            errors='replace',env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_OPTIONAL_LOCKS='0'))
        return p.stdout.strip() if not p.returncode else None
    except (OSError,subprocess.TimeoutExpired):
        return None
def identify(root):
    """Read only SKILL.md files immediately below a skill root or a remote-skill bucket."""
    roots=[root,root/'remote-skills']
    for r in roots:
        if not r.is_dir():continue
        for f in r.glob('*/SKILL.md'):
            text=f.read_text(encoding='utf-8-sig',errors='replace')
            name=re.search(r'(?m)^name:\s*["\x27]?([a-z0-9-]+)',text)
            name=name.group(1) if name else f.parent.name
            m=re.search(r'(?im)^(?:# [^\n]*?\bV|version:\s*["\x27]?v?)(\d+\.\d+\.\d+)\b',text)
            yield name, f.parent.resolve(), (m.group(1) if m else '?')
def main():
    ap=argparse.ArgumentParser(description='只读对比当前仓库和五个已安装模块。仅 --online 查询两个指定的公开 GitHub 仓库。')
    ap.add_argument('--root',type=Path,action='append',default=[],help='额外的 skills 父目录，可重复传入')
    ap.add_argument('--bundles',type=Path,help='另查该目录下的 CoursePaperSkills-Windows-*.zip 清单，不解压、不安装')
    ap.add_argument('--online',action='store_true',help='只读查询外部扩展的公开 main 提交，需要 Git')
    a=ap.parse_args()
    for row in (BASE/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
        h,n=row.split('  ',1)
        p=(BASE/n).resolve()
        if not p.is_relative_to(BASE) or not p.is_file() or digest(p)!=h:
            print('PACKAGE_CHANGED',n)
            return 2
    data=json.loads((BASE/'manifest.json').read_text(encoding='utf-8-sig'))
    if inventory(BASE/'skills')!=data['files']:
        print('PACKAGE_CHANGED   skills 下载内容有增减或字节变化')
        return 2
    tag=data['version']
    print('PACKAGE_OK',tag,len(data['files']),'files')
    found={k:{} for k in [*data['local_ui_sha256'],*UPSTREAMS]}
    user=Path.home()
    dirs=[user/'.agents/skills',user/'.codex/skills',*a.root]
    if os.getenv('CODEX_HOME'):dirs.append(Path(os.environ['CODEX_HOME'])/'skills')
    for parent in dirs:
        for name,folder,ver in identify(parent):
            if name in found:found[name][folder]=ver
    review=False
    for name,ui in data['local_ui_sha256'].items():
        rows=found[name]
        if not rows:print('NOT_FOUND',name,'未在已查路径中发现，不能断言未安装')
        if len(rows)>1:print('MULTIPLE',name,'同名副本，请核对实际启用位置');review=True
        for folder,v in rows.items():
            inv=inventory(folder)
            keys={k.split('/',1)[1]:h for k,h in data['files'].items()if k.startswith(name+'/')}
            if inv.get('agents/openai.yaml')==ui: keys['agents/openai.yaml']=ui
            changes=sorted(k for k in set(inv)|set(keys) if inv.get(k)!=keys.get(k))
            status='MATCH'
            if changes:
                status='REVIEW'
                if release(v) and release(v)>release(tag):status='LOCAL_NEWER'
                if release(v) and release(v)<release(tag):status='LOCAL_OLDER'
                review=True
            print(status,name,v,folder)
            for f in changes:print('  -',f)
    if a.bundles:
        if not a.bundles.is_dir():print('CHECK_PATH',a.bundles);review=True
        for archive in sorted(a.bundles.glob('CoursePaperSkills-Windows-*.zip')):
            try:
                with zipfile.ZipFile(archive) as z:
                    mi=[p for p in z.infolist() if p.filename.rsplit('/',1)[-1]=='manifest.json']
                    if len(mi)!=1 or mi[0].file_size>2_000_000:raise ValueError()
                    manifest=json.loads(z.read(mi[0]))
                    version=str(manifest['version'])
                    if not release(version):raise ValueError()
                    stat='BUNDLE'
                    if release(version)>release(tag):stat='NEWER_BUNDLE';review=True
                    elif release(version)==release(tag) and manifest!=data:stat='OTHER_BUNDLE';review=True
                    print(stat,archive.name,version,'仅比较清单，不证明来源')
            except (KeyError,TypeError,ValueError,OSError,zipfile.BadZipFile,RuntimeError):
                print('CHECK_BUNDLE',archive.name);review=True
    for name,(repo,snapshot) in UPSTREAMS.items():
        ref=snapshot
        if a.online:
            row=git(['ls-remote','--refs','https://github.com/'+repo+'.git','refs/heads/main'])
            if row and re.match(r'^[a-f0-9]{40}\s',row):
                ref=row.split()[0]
                print('UPSTREAM_MAIN',repo,ref)
                if ref!=snapshot:print('UPSTREAM_CHANGED',name,'请先核对兼容性');review=True
            else:print('UPSTREAM_UNKNOWN',name,'未查到远端版本，仅列已知快照');review=True
        else: print('REFERENCE',repo,ref)
        if not found[name]:print('EXTERNAL_NOT_FOUND',name,'独立安装时请核对原目录')
        for path,v in found[name].items():
            root=next((p for p in [path,path.parent] if (p/'.git').exists()),None)
            sha=git(['-C',str(root),'rev-parse','HEAD']) if root else None
            if not sha:print('EXTERNAL_UNVERIFIED',name,path,'没有独立 Git 提交记录');continue
            state=git(['-C',str(root),'status','--porcelain','--untracked-files=no'])
            ok=sha==ref and state==''
            print('EXTERNAL_COMMIT_MATCH' if ok else 'EXTERNAL_REVIEW',name,sha,path)
            review=review or not ok
    print('只读完成。未更改安装项。NOT_FOUND 和 UNVERIFIED 均不代表版本一致。')
    return 1 if review else 0
if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,KeyError,ValueError)as err:
        print('CHECK_FAILED',err,file=sys.stderr)
        sys.exit(2)
