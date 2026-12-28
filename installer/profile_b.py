"""Prepare the B-only image profile after applying the selected board modules."""

from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent


def install_board(base: Path) -> None:
    """Install the B upgrade guard and native board compatibility version."""
    subprocess.run(["patch", "-p1", "-i", HERE / "b/board.patch"], cwd=base, check=True)
    shutil.copyfile(HERE / "layout.sh", base / "lib/g5-layout.sh")
    shutil.copyfile(HERE / "b/partitions", base / "etc/g5-partitions")


def prepare(root: Path) -> None:
    """Configure a fresh 25.12.7 source tree for B without changing other builds."""
    target = root / "target/linux/qualcommax"
    base = target / "ipq807x/base-files"
    if (base / "usr/sbin/nbg7815-extroot").exists():
        raise ValueError("Layout B cannot include the legacy Extroot implementation")
    subprocess.run(["patch", "-p1", "-i", HERE / "b/target.patch"], cwd=target, check=True)
    install_board(base)
    patches = root / "package/system/fstools/patches"
    patches.mkdir(exist_ok=True)
    shutil.copyfile(HERE / "b/partname.patch", patches / "910-partname-root-disk.patch")


if __name__ == "__main__":
    prepare(Path("openwrt"))
