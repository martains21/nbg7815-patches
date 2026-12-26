"""Collect only this board's firmware, build metadata and checksums."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess

TARGET = Path("openwrt/bin/targets/qualcommax/ipq807x")


def collect(target: Path, output: Path) -> None:
    """Require each image and write a checksum file covering every distributed file."""
    for suffix in ("squashfs-sysupgrade.bin", "squashfs-factory.bin", "initramfs-uImage.itb"):
        images = list(target.glob("*zyxel_nbg7815-" + suffix))
        if len(images) != 1 or not images[0].stat().st_size:
            raise ValueError(f"Expected one nonempty NBG7815 {suffix}")
        shutil.copy(images[0], output)
    for pattern in ("*.buildinfo", "*nbg7815*.manifest"):
        for source in target.glob(pattern):
            shutil.copy(source, output)
    shutil.copy("CHANGELOG.md", output)
    with (output / "sha256sums").open("w") as sums:
        for file in sorted(output.iterdir()):
            if file.name == "sha256sums":
                continue
            with file.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            print(f"{digest}  {file.name}", file=sums)


if __name__ == "__main__":
    with Path("dist/modules.txt").open("a") as report:
        print("PSKEY policy: bundled with bluetooth", file=report)
        print("Bluetooth startup: manual", file=report)
        for name in ("VERSION", "EXTRA_PACKAGES"):
            print(f"{name}={os.getenv(name, '')}", file=report)
        for directory in (".", "openwrt"):
            print(f"{directory} revision", file=report, flush=True)
            subprocess.run(["git", "rev-parse", "HEAD"], cwd=directory, stdout=report, check=True)
    collect(TARGET, Path("dist"))
