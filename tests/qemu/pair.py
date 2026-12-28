"""Test both directions of the layout B compatibility boundary and eMMC writes."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

import disk
import installer
import native
import stock


def check_pair(inputs: Path, official: Path, directory: Path) -> None:
    """Use the actual installer, B upgrade, and stock image on a private disk."""
    upgrade = directory / "b-sysupgrade.bin"
    initial = directory / "b-install-ERASE.bin"
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        kernel = stock.prepare(inputs, work, official, initial)
        root = work / "root"
        (root / "sysupgrade.tar").rename(root / "tmp/install.bin")
        shutil.copyfile(upgrade, root / "tmp/rejected.bin")
        parts = native.layout("B")
        native.create_disk(work, parts)
        image = work / "test.img"
        installer.pack(work)
        installer.install(kernel, work, "pair-stock")
        (root / "tmp/rejected.bin").rename(root / "tmp/upgrade.bin")
        shutil.copyfile(official, root / "tmp/rejected.bin")
        with tarfile.open(upgrade) as archive:
            prefix, = [m.name for m in archive if m.isdir() and m.name.startswith("sysupgrade-")]
            fit, system = [archive.extractfile(f"{prefix}/{name}").read() for name in ("kernel", "root")]
        rom = work / "system.img"
        rom.write_bytes(system)
        for path in ("lib/upgrade/platform.sh", "lib/g5-layout.sh", "etc/g5-partitions", "etc/board.d/02_network"):
            script = subprocess.check_output(["unsquashfs", "-cat", rom, path], text=True)
            if path.endswith("02_network"):
                if "ucidef_set_compat_version 2.0" not in script:
                    raise RuntimeError("Missing B compatibility default")
                continue
            (root / path).write_text(script.replace("mmcblk0p", "vda").replace("mmcblk0", "vda"))
        (root / "etc/config/system").write_text("config system\n\toption compat_version '2.0'\n")
        settings = native.settings_archive()
        (root / "settings.tgz").write_bytes(settings)
        installer.pack(work)
        backup = disk.digest_range(image, 0, 16418)
        for phase, slot, marker in (("restore", 8, settings), ("clean", 4, bytes(4096))):
            installer.install(kernel, work, "pair-" + phase)
            if backup != disk.digest_range(image, 0, 16418):
                raise RuntimeError("GPT or p1 changed during B upgrade")
            with image.open("rb") as stream:
                for number, expected in ((slot - 1, fit), (slot, system), (10, marker)):
                    stream.seek(parts[number - 1].start * 512)
                    if stream.read(len(expected)) != expected:
                        raise RuntimeError(f"B {phase} incorrect p{number} payload")
            print(phase, "B slot and p10 OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("official", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    check_pair(args.inputs.resolve(), args.official, args.directory)
