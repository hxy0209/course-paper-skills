"""Build a byte-stable installation archive from a verified release allowlist."""
import hashlib
import importlib.util
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("manager", root / "manage.py")
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


def main():
    m, _ = manager.load_release()
    names = set(m["extras"]) | {"skills/" + p for p in m["files"]} | {"manage.py", "manifest.json"}
    expected = "".join(manager.digest((root/n).read_bytes()) + "  " + n + "\n" for n in sorted(names))
    if (root/"SHA256SUMS.txt").read_bytes() != expected.encode():
        raise ValueError("release inventory mismatch")
    version = m["version"]
    dest = root/f"CoursePaperSkills-Windows-v{version}.zip"
    sums = dest.with_suffix(".zip.sha256")
    if sums.exists():
        raise FileExistsError(sums)
    with zipfile.ZipFile(dest, "x") as z:
        for name in sorted(names | {"SHA256SUMS.txt"}):
            item = zipfile.ZipInfo(f"CoursePaperSkills-{version}/{name}", (1980, 1, 1, 0, 0, 0))
            item.create_system = 0
            item.external_attr = 32
            z.writestr(item, (root/name).read_bytes())
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    with sums.open("xb") as f:
        f.write(f"{digest}  {dest.name}\n".encode())
    print(digest, dest.name)


if __name__ == "__main__":
    main()
