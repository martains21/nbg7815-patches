"""Prepare disposable ARM64 lab inputs for an OpenWrt 25.12.7 storage build."""
from pathlib import Path
import subprocess
import sys
import tempfile

import disk
import from_image
import run


def prepare(lab: Path) -> None:
    """Fetch pinned ARM64 inputs and build private test disks without root access."""
    base = "https://downloads.openwrt.org/releases/25.12.7"
    files = [f"targets/armsr/armv8/{run.PREFIX}{suffix}" for suffix in ("kernel.bin", "targz-rootfs.tar.gz")]
    files.extend(f"packages/aarch64_generic/base/{name}.apk" for name, _, _ in disk.PACKAGES)
    for name in files:
        # run.unpack_rom, disk.prepare and disk.boot verify the hashes before use.
        subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
                        f"{base}/{name}", "-o", lab / Path(name).name], check=True)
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
    image, = Path(sys.argv[1]).glob("*zyxel_nbg7815-squashfs-sysupgrade.bin")
    with tempfile.TemporaryDirectory() as temp:
        lab = Path(temp)
        prepare(lab)
        try:
            from_image.exercise(image, lab)
        except (RuntimeError, subprocess.SubprocessError):
            for log in sorted(lab.glob("*.log")):
                print(log.name, log.read_text(errors="replace")[-1800:], file=sys.stderr)
            raise
