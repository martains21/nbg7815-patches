"""Check the official NBG7815 clean writer on isolated ARM64 disks."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from uuid import uuid4

import installer
import native
import run


def prepare(inputs: Path, work: Path, firmware: Path, target: Path) -> Path:
    """Use release upgrade scripts with virtio names and the test board identity."""
    kernel = native.prepare(inputs, work)
    root = work / "root"
    for name in ("tmp", "proc", "dev", "sys"):
        (root / name).mkdir(exist_ok=True)
    shutil.copyfile(run.HERE / "installer_init", root / "init")
    (root / "init").chmod(0o755)
    run.checked(firmware, "3201f1ed05a6919838f58c6fec954d0c7be69bd6b94e64161d6c18cc747fa105")
    shutil.copyfile(target, root / "sysupgrade.tar")
    rom = work / "stock.squashfs"
    with tarfile.open(firmware) as archive:
        rom.write_bytes(archive.extractfile("sysupgrade-zyxel_nbg7815/root").read())
    for name in ("functions.sh", "upgrade/common.sh", "upgrade/emmc.sh",
                 "upgrade/fwtool.sh", "upgrade/platform.sh"):
        script = subprocess.check_output(["unsquashfs", "-cat", rom, f"lib/{name}"], text=True)
        if name == "functions.sh":
            script = script.replace("mmcblk*p*", "vda[0-9]*").replace('ROOTDEV="mmcblk*"', 'ROOTDEV="vda"')
        (root / "lib" / name).write_text(script)
    for path in ("sbin/sysupgrade", "usr/libexec/validate_firmware_image"):
        (root / path).write_bytes(subprocess.check_output(["unsquashfs", "-cat", rom, path]))
        (root / path).chmod(0o755)
    installer.pack(work)
    return kernel


def layout(variant: str) -> list[native.Partition]:
    """Build the original, merged legacy or proposed B partition map."""
    if variant == "B":
        return native.layout("B")
    parts = []
    for line in (run.HERE.parents[1] / "installer/factory").read_text().splitlines():
        _, start, size, name = line.split()
        parts.append(native.Partition(name, int(start), int(size), uuid4()))
    if variant == "merged":
        parts = parts[:9] + [native.Partition("nbg", parts[9].start, native.END - parts[9].start, uuid4())]
    return parts


def exercise(work: Path, kernel: Path, variant: str, slot: int) -> None:
    """Check slot contents and the location of the clean-install reset marker."""
    parts = layout(variant)
    native.create_disk(work, parts)
    image = work / "test.img"
    with tarfile.open(work / "root/sysupgrade.tar") as archive:
        prefix, = [m.name for m in archive if m.isdir() and m.name.startswith("sysupgrade-")]
        fit, rom = [archive.extractfile(f"{prefix}/{name}").read()
                    for name in ("kernel", "root")]
    fit_offset = parts[slot - 2].start * 512
    root_offset = parts[slot - 1].start * 512
    reset = root_offset + ((len(rom) + 65535) & ~65535)
    if len(fit) > parts[slot - 2].size * 512 or reset + 4096 > parts[slot].start * 512:
        raise ValueError("Image exceeds factory slot or leaves no room for the reset marker")
    markers = [part.start * 512 for index, part in enumerate(parts, 1) if index not in (slot - 1, slot)]
    with image.open("r+b") as disk:
        for offset in [*markers, reset]:
            disk.seek(offset)
            disk.write(b"X" * 4096)
        disk.seek(0)
        gpt = disk.read(34 * 512)
    installer.install(kernel, work, f"stock-{slot}")
    with image.open("rb") as disk:
        for offset, expected in [(0, gpt), (fit_offset, fit), (root_offset, rom), (reset, bytes(4096)),
                                 *((offset, b"X" * 4096) for offset in markers)]:
            disk.seek(offset)
            if disk.read(len(expected)) != expected:
                raise RuntimeError(f"{variant} slot {slot}: unexpected bytes at {offset}")
    image.unlink()
    print(variant, slot, "FIT, root, reset after SquashFS, GPT and partition markers OK", flush=True)


def check_clean(inputs: Path, firmware: Path, target: Path) -> None:
    """Check the target with the pinned official writer, without running target code."""
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        kernel = prepare(inputs, work, firmware, target)
        for variant in ("factory", "merged", "B"):
            for slot in (4, 8):
                exercise(work, kernel, variant, slot)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--target", type=Path)
    args = parser.parse_args()
    check_clean(args.inputs.resolve(), args.firmware, args.target or args.firmware)
