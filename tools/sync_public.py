"""Copy the backend into the separate public repo folder (never keys, db, output or notes).

python tools/sync_public.py [target]        default target: D:/Projects/newsapp-backend
Then commit + push from the target folder."""
import shutil, sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
DST = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("D:/Projects/newsapp-backend")
INCLUDE = ["README.md", "requirements.txt", ".gitignore", ".github", "pipeline", "tools", "sources"]
SKIP_NAMES = {"__pycache__", ".env", "state", "out", "sources_checked.csv"}
SKIP_SUFFIX = (".pyc", ".db")


def skip(p: Path):
    return (p.name in SKIP_NAMES or p.name.endswith(SKIP_SUFFIX)
            or "service-account" in p.name or p.name.startswith(".env"))


def copy(src: Path, dst: Path):
    if skip(src):
        return
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for c in src.iterdir():
            copy(c, dst / c.name)
    else:
        shutil.copy2(src, dst)


def main():
    DST.mkdir(parents=True, exist_ok=True)
    for name in INCLUDE:                       # replace each included path fully
        t = DST / name
        if t.is_dir():
            shutil.rmtree(t)
        elif t.exists():
            t.unlink()
        copy(SRC / name, t)
    leaked = [p for p in DST.rglob("*") if ".git" not in p.parts and skip(p)]
    if leaked:
        raise SystemExit(f"refusing: private files in target: {leaked}")
    print("synced to", DST)


if __name__ == "__main__":
    main()
