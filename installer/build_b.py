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


def pack(work: Path, root: Path, output: Path, *, installer: bool) -> None:
    """Write the selected root with a shared FIT and metadata for host fwtool."""
    (work / "CONTROL").write_text(f"BOARD={BOARD}\n")
    with tarfile.open(output, "x", format=tarfile.USTAR_FORMAT) as tar:
        directory = tarfile.TarInfo("sysupgrade-" + BOARD + "/")
        directory.type = tarfile.DIRTYPE
        directory.mode = 0o755
        tar.addfile(directory)
        for name, path in (("CONTROL", work / "CONTROL"), ("kernel", work / "kernel"), ("root", root)):
            tar.add(path, directory.name + name)
    message = "Experimental layout B installer. Erases p10 and p11. Disable Keep settings."
    metadata = {
        "metadata_version": "1.1", "compat_version": "1.0" if installer else "2.0",
        "compat_message": message if installer else "Requires NBG7815 layout B.",
        "supported_devices": ["zyxel,nbg7815"] if installer else ["Requires layout B"],
        "version": {"dist": "OpenWrt", "version": "25.12.7", "target": "qualcommax/ipq807x", "board": BOARD},
    }
    if not installer:
        metadata["new_supported_devices"] = ["zyxel,nbg7815"]
    output.with_suffix(".json").write_text(json.dumps(metadata) + "\n")


def extract_project(work: Path, firmware: Path) -> None:
    """Accept only the B-compatible sysupgrade from the matching source build."""
    metadata = json.loads(subprocess.check_output(["fwtool", "-i", "-", firmware]))
    if (metadata.get("compat_version") != "2.0" or
            "zyxel,nbg7815" not in metadata.get("new_supported_devices", [])):
        raise ValueError("Expected the NBG7815 B sysupgrade")
    with tarfile.open(firmware) as archive:
        for name in ("kernel", "root"):
            part = archive.getmember("sysupgrade-" + BOARD + "/" + name)
            limit = (6 if name == "kernel" else 60) * 1024**2
            if not part.isfile() or not 0 < part.size <= limit:
                raise ValueError(f"Invalid {name} for the factory slot")
            (work / name).write_bytes(archive.extractfile(part).read())
    layout = subprocess.check_output(["unsquashfs", "-cat", work / "root", "etc/g5-partitions"])
    if layout != (HERE / "b/partitions").read_bytes():
        raise ValueError("Layout B partition map mismatch")


def assemble(inputs: Path, firmware: Path, output: Path, library: Path | None) -> None:
    """Stage both images in a new directory, without modifying the input firmware."""
    output.mkdir()
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        upgrade = output / "b-sysupgrade.bin"
        if library is None:
            extract_project(work, firmware)
            shutil.copyfile(firmware, upgrade)
        else:
            build.payload(work, firmware, scoped_library=library)
            pack(work, work / "root", upgrade, installer=False)
        pack(work, installer_root(work, inputs), output / "b-install-ERASE.bin", installer=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--lab-library", type=Path, help="Patched ARM64 libfstools for the stock lab only")
    args = parser.parse_args()
    assemble(args.inputs, args.firmware, args.output, args.lab_library)
