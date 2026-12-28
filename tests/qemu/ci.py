"""Prepare disposable ARM64 lab inputs for an OpenWrt 25.12.7 storage build."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

import disk
import from_image
import run
import stock


STOCK = "openwrt-25.12.7-qualcommax-ipq807x-zyxel_nbg7815-squashfs-sysupgrade.bin"


def prepare(lab: Path, *, storage: bool = True, writer: bool = False) -> None:
    """Fetch pinned ARM64 inputs and build private test disks without root access."""
    base = "https://downloads.openwrt.org/releases/25.12.7"
    files = [f"targets/armsr/armv8/{run.PREFIX}{suffix}" for suffix in ("kernel.bin", "targz-rootfs.tar.gz")]
    if writer:
        files.append(f"targets/qualcommax/ipq807x/{STOCK}")
    if storage:
        files.extend(f"packages/aarch64_generic/base/{name}.apk" for name, _, _ in disk.PACKAGES)
    for name in files:
        # run.unpack_rom, disk.prepare and disk.boot verify the hashes before use.
        subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
                        f"{base}/{name}", "-o", lab / Path(name).name], check=True)
    if not storage:
        return
    full = lab / "full"
    full.mkdir()
    subprocess.run(["sh", run.HERE / "layout.sh"], cwd=full, check=True)
    data = lab / "mock/g5-data"
    data.mkdir(parents=True)
    (data / "check").write_text("data-kept\n")
    (lab / "disks").mkdir()
    image = lab / "disks/empty.img"
    with image.open("xb") as stream:
        stream.truncate(96 * 1024**2)
    subprocess.run(["mkfs.ext4", "-q", "-F", "-L", "overlay", "-d", data.parent, image], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--writer-only", action="store_true")
    args = parser.parse_args()
    image, = args.directory.glob("*zyxel_nbg7815-squashfs-sysupgrade.bin")
    with tempfile.TemporaryDirectory() as temp:
        lab = Path(temp)
        report = (image.parent / "modules.txt").read_text().splitlines()
        storage = not args.writer_only and "Direct Extroot: enabled" in report
        prepare(lab, storage=storage, writer=True)
        stock.check_clean(lab, lab / STOCK, image)
        if not storage:
            sys.exit(0)
        try:
            from_image.exercise(image, lab)
        except (RuntimeError, subprocess.SubprocessError):
            for log in sorted(lab.glob("*.log")):
                print(log.name, log.read_text(errors="replace")[-1800:], file=sys.stderr)
            raise
