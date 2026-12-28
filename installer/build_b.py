"""Build the experimental B SquashFS installer from the pinned 25.12.7 baseline."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

import build

HERE = Path(__file__).resolve().parent
BOARD = "zyxel_nbg7815"


def installer_root(work: Path, inputs: Path) -> Path:
    """Pack a temporary PID 1 and the final root, sharing the same gzip kernel."""
    root = build.tools(work, inputs)
    (root / "sbin").mkdir()
    for name in ("pivot_root", "reboot"):
        (root / "sbin" / name).symlink_to("../bin/busybox")
    shutil.copyfile(HERE / "b/init", root / "sbin/init")
    (root / "sbin/init").chmod(0o755)
    (root / "etc/preinit").symlink_to("/sbin/init")
    shutil.copyfile(HERE / "layout.sh", root / "lib/g5-layout.sh")
    shutil.copyfile(HERE / "factory", root / "etc/factory")
    shutil.copyfile(HERE / "b/merged", root / "etc/merged")
    shutil.copyfile(HERE / "b/partitions", root / "etc/g5-partitions")
    shutil.copyfile(HERE / "b/install", root / "etc/install")
    shutil.copyfile(work / "root", root / "etc/system.img")
    with (root / "etc/manifest").open("w") as manifest:
        for name in ("system.img", "factory", "merged", "g5-partitions"):
            print(sha256((root / "etc" / name).read_bytes()).hexdigest(), " /etc/" + name, file=manifest)
    image = work / "installer.squashfs"
    subprocess.run(["mksquashfs", root, image, "-all-root", "-no-xattrs", "-noappend",
                    "-comp", "xz", "-b", "256k", "-processors", "2", "-no-progress",
                    "-p", "dev/console c 600 0 0 5 1"], check=True)
    with image.open("ab") as stream:
        stream.write(bytes(-stream.tell() % 65536))
    if image.stat().st_size >= 60 * 1024**2:
        raise ValueError("Installer does not fit the factory rootfs slot")
    return image


def assemble(inputs: Path, firmware: Path, output: Path) -> None:
    """Create an unsigned sysupgrade tar and the clean-only metadata for fwtool."""
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        build.payload(work, firmware, layout_b=True)
        root = installer_root(work, inputs)
        (work / "CONTROL").write_text(f"BOARD={BOARD}\n")
        with tarfile.open(output, "x", format=tarfile.USTAR_FORMAT) as tar:
            directory = tarfile.TarInfo("sysupgrade-" + BOARD + "/")
            directory.type = tarfile.DIRTYPE
            directory.mode = 0o755
            tar.addfile(directory)
            for name, path in (("CONTROL", work / "CONTROL"), ("kernel", work / "kernel"), ("root", root)):
                tar.add(path, directory.name + name)
    metadata = {
        "metadata_version": "1.1", "compat_version": "1.0",
        "compat_message": "Experimental layout B installer. Erases p10 and p11. Disable Keep settings.",
        "supported_devices": ["zyxel,nbg7815"],
        "version": {"dist": "OpenWrt", "version": "25.12.7", "target": "qualcommax/ipq807x", "board": BOARD},
    }
    output.with_suffix(".json").write_text(json.dumps(metadata) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    assemble(args.inputs, args.firmware, args.output)
