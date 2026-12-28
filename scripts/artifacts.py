"""Collect only this board's firmware, build metadata and checksums."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

TARGET = Path("openwrt/bin/targets/qualcommax/ipq807x")


def check_fit(image: Path, *, storage: bool) -> None:
    """Require a stock-loader kernel and validate the selected storage DTB if enabled."""
    with tarfile.open(image, "r:") as archive, tempfile.TemporaryDirectory() as work:
        kernel, = [item for item in archive if item.name.endswith("/kernel") and item.isfile()]
        fit = Path(work) / "kernel.itb"
        fit.write_bytes(archive.extractfile(kernel).read())
        config = "/configurations/config@nbg7815"
        kernel_node = subprocess.check_output(["fdtget", fit, config, "kernel"], text=True).strip()
        compression = subprocess.check_output(["fdtget", fit, "/images/" + kernel_node, "compression"],
                                              text=True).strip()
        if compression != "gzip":
            raise ValueError(f"Expected gzip for the factory bootloader, got {compression}")
        if not storage:
            return
        node = subprocess.check_output(["fdtget", fit, config, "fdt"],
                                       text=True).strip()
        data = subprocess.check_output(["fdtget", "-t", "bx", fit, "/images/" + node, "data"])
        dtb = Path(work) / "nbg7815.dtb"
        dtb.write_bytes(bytes(int(value, 16) for value in data.split()))
        args = subprocess.check_output(["fdtget", dtb, "/chosen", "bootargs-append"], text=True)
        if "fstools_ignore_partname=1" not in args.split():
            raise ValueError("Missing NBG7815 rootdisk option in the sysupgrade device tree")


def collect(target: Path, output: Path) -> None:
    """Require each image and write a checksum file covering every distributed file."""
    for suffix in ("squashfs-sysupgrade.bin", "squashfs-factory.bin", "initramfs-uImage.itb"):
        images = list(target.glob("*zyxel_nbg7815-" + suffix))
        if len(images) != 1 or not images[0].stat().st_size:
            raise ValueError(f"Expected one nonempty NBG7815 {suffix}")
        if suffix == "squashfs-sysupgrade.bin":
            check_fit(images[0], storage=os.getenv("EXTENDED_STORAGE") == "true")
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
