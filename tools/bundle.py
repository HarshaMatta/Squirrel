"""Build a deterministic local CLI archive. No publishing or license inference."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__", "__main__", "baselines", "compression", "interface", "notes", "graph", "retrieval", "vault", "writer")


def bundle(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "x") as archive:
        archive.writestr(ZipInfo("__main__.py"), "from memengine.__main__ import main\nmain()\n")
        for name in MODULES:
            source = ROOT / "memengine" / (name + ".py")
            if source.is_symlink():
                raise ValueError("unexpected module symlink")
            archive.writestr(ZipInfo(source.relative_to(ROOT).as_posix()), source.read_bytes())
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    print(bundle(cli.parse_args().path))
