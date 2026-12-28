"""Exercise stock fstools on private GPT images. No access to host devices."""

from dataclasses import dataclass
import argparse
import gzip
import io
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from zlib import crc32

import run

SECTORS = 7405568
END = SECTORS - 33
LINUX = UUID("0fc63daf-8483-4772-8e79-3d69d8477de4")
VARIANTS = ("B", "C", "D12", "D16")
SLOTS = ("header", "0:HLOS", "rootfs", "0:WIFIFW",
         "header_1", "0:HLOS_1", "rootfs_1", "0:WIFIFW_1")


@dataclass(frozen=True)
class Partition:
    """Synthetic GPT entry with a sector range and a unique boot identifier."""

    name: str
    start: int
    size: int
    guid: UUID


def layout(variant: str) -> list[Partition]:
    """Keep the original slot boundaries for B and D. Only C moves both slots."""
    if variant not in VARIANTS:
        raise ValueError(f"Unknown GPT layout: {variant}")
    if variant == "C":
        sizes = (1, 16, 128, 4)
        start = (END // 2048 - 2 * sum(sizes)) * 2048
        first, name = 2048, "rootfs_data"
    else:
        kernel = 6 if variant == "B" else int(variant[1:])
        sizes = (1, kernel, 66 - kernel, 4)
        start = 16418
        first, name = 34, "backup"
    parts = [Partition(name, first, start - first, uuid4())]
    for name, mib in zip(SLOTS, sizes * 2, strict=True):
        parts.append(Partition(name, start, mib * 2048, uuid4()))
        start += mib * 2048
    if variant != "C":
        parts.append(Partition("rootfs_data", start, END - start, uuid4()))
    return parts


def create_disk(work: Path, parts: list[Partition]) -> None:
    """Create a new sparse test image with a protective MBR and redundant GPT."""
    entries = bytearray(128 * 128)
    for index, part in enumerate(parts):
        struct.pack_into("<16s16sQQQ72s", entries, index * 128, LINUX.bytes_le,
                         part.guid.bytes_le, part.start, part.start + part.size - 1,
                         0, part.name.encode("utf-16le"))
    disk_id = uuid4()
    with (work / "test.img").open("xb") as disk:
        disk.truncate(SECTORS * 512)
        disk.seek(446)
        disk.write(struct.pack("<B3sB3sII", 0, b"\0\2\0", 0xee, b"\xff" * 3, 1, SECTORS - 1))
        disk.seek(510)
        disk.write(b"\x55\xaa")
        for lba, other, table in ((1, SECTORS - 1, 2), (SECTORS - 1, 1, END)):
            header = bytearray(92)
            struct.pack_into("<8sIIIIQQQQ16sQIII", header, 0, b"EFI PART", 65536, 92,
                             0, 0, lba, other, 34, END - 1, disk_id.bytes_le,
                             table, 128, 128, crc32(entries))
            struct.pack_into("<I", header, 16, crc32(header))
            disk.seek(lba * 512)
            disk.write(header)
            disk.seek(table * 512)
            disk.write(entries)
        rom = (work / "rom").read_bytes()
        for part in parts:
            if part.name in ("rootfs", "rootfs_1"):
                if len(rom) >= part.size * 512:
                    raise ValueError("SquashFS exceeds test slot")
                disk.seek(part.start * 512)
                disk.write(rom)


def prepare(inputs: Path, work: Path) -> Path:
    """Use the unpatched release ROM with a readout hook instead of the EFI hook."""
    kernel = run.checked(inputs / (run.PREFIX + "kernel.bin"),
                         "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711")
    archive = run.checked(inputs / (run.PREFIX + "targz-rootfs.tar.gz"),
                          "a9214c87714e1f7ba3aee316b4bf3d6a04ceb11cb3af27f88d2497cad12b26be")
    root = work / "root"
    root.mkdir()
    subprocess.run(["tar", "-xzf", archive, "-C", root], check=True)
    (root / "lib/preinit/79_move_config").unlink()
    shutil.copyfile(run.HERE / "native_probe", root / "lib/preinit/81_native_probe")
    run.pack_rom(root, work)
    return kernel


def boot(kernel: Path, work: Path, root: str, options: str, *, extra_disk: bool = False) -> str:
    """Boot a single disconnected VM, returning its serial console output."""
    args = ["qemu-system-aarch64", "-machine", "virt", "-cpu", "cortex-a57", "-accel", "tcg",
            "-m", "1024", "-nographic", "-no-reboot", "-nic", "none", "-monitor", "none",
            "-kernel", kernel, "-append", f"console=ttyAMA0 root={root} rootfstype=squashfs rootwait ro {options}"]
    if extra_disk:
        args.extend(["-drive", "if=none,file=extra/test.img,format=raw,id=extra",
                     "-device", "virtio-blk-pci,drive=extra,serial=g5-extra"])
    args.extend(["-drive", "if=none,file=test.img,format=raw,id=disk",
                 "-device", "virtio-blk-pci,drive=disk,serial=g5-native"])
    return subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=100, check=True, text=True, errors="replace").stdout


def settings_archive() -> bytes:
    """Produce the gzip tar stream that emmc_copy_config writes at byte zero."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        item = tarfile.TarInfo("etc/native-saved")
        item.size = 8
        archive.addfile(item, io.BytesIO(b"restored"))
    return gzip.compress(buf.getvalue(), mtime=0)


def exercise(inputs: Path, variant: str, fs: str) -> None:
    """Simulate emmc.sh writes offline and test real mount_root on both slots."""
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        kernel = prepare(inputs, work)
        parts = layout(variant)
        create_disk(work, parts)
        data = next(i for i, part in enumerate(parts, 1) if part.name == "rootfs_data")
        options = f"fstools_overlay_fstype={fs} fstools_partname_fallback_scan=1"
        for phase, slot, payload in (("first", 4, None), ("restart", 4, None),
                                     ("upgrade", 8, settings_archive()), ("clean", 4, bytes(4096))):
            if payload is not None:
                with (work / "test.img").open("r+b") as image:
                    image.seek(parts[data - 1].start * 512)
                    image.write(payload)
            log = boot(kernel, work, f"PARTUUID={parts[slot - 1].guid}", options)
            expected = "restart" if phase == "restart" else "first"
            if (f"/dev/vda{data} /overlay {fs} rw," not in log or
                    f"NATIVE {expected}" not in log or "NATIVE done" not in log or
                    ("NATIVE restored" in log) != (phase == "upgrade") or
                    log.count("- config restore -") != int(phase == "upgrade")):
                raise RuntimeError(f"{variant} {fs} {phase}\n{log[-2600:]}")
            print(variant, fs, phase, "OK", flush=True)


def check_collision(inputs: Path, variant: str, fs: str) -> None:
    """Compare global PARTUUID fallback to a scoped device path on disposable disks."""
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        kernel = prepare(inputs, work)
        parts = layout(variant)
        create_disk(work, parts)
        extra = work / "extra"
        extra.mkdir()
        (extra / "rom").touch()
        create_disk(extra, layout("B"))
        data = next(i for i, part in enumerate(parts, 1) if part.name == "rootfs_data")
        options = f"fstools_overlay_fstype={fs}"
        # The path-based run must not modify the blank data partition on disk A.
        log = boot(kernel, work, "/dev/vdb4", options, extra_disk=True)
        if f"/dev/vdb{data} /overlay {fs} rw," not in log or "NATIVE done" not in log:
            raise RuntimeError(f"Device-scoped selection failed\n{log[-1800:]}")
        print("Device path selected the system disk", flush=True)
        log = boot(kernel, work, f"PARTUUID={parts[3].guid}",
                   options + " fstools_partname_fallback_scan=1", extra_disk=True)
        if f"/dev/vda10 /overlay {fs} rw," in log:
            raise RuntimeError("Unsafe global search selected the extra disk")
        if f"/dev/vdb{data} /overlay {fs} rw," not in log or "NATIVE restart" not in log:
            raise RuntimeError(f"PARTUUID selection failed\n{log[-1800:]}")
        print("PARTUUID selected the system disk", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("variant", choices=VARIANTS)
    parser.add_argument("fs", choices=("ext4", "f2fs"))
    parser.add_argument("--collision", action="store_true")
    args = parser.parse_args()
    test = check_collision if args.collision else exercise
    test(args.inputs.resolve(), args.variant, args.fs)
