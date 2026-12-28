"""Run the NBG7815 APPSBL partition lookup on synthetic GPTs with Unicorn 2."""

import argparse
from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import zipfile

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP)

import native

BASE = 0x4A900000 - 0x12000
DEVICE = 0x50000000
READ = DEVICE + 0x1000
HEAP = DEVICE + 0x10000
STACK = DEVICE + 0xF0000


@dataclass(frozen=True)
class Loader:
    """File offsets for one exact factory ELF, before relocation."""

    filename: str
    sha256: str
    allocate: int
    release: int
    lookup: int
    select: int
    formatted: int
    compression: int
    decompress: int


LOADERS = (
    Loader("mtd14_appsbl.bin", "8db01dab3242bd427a2f8c61ccbf679a592672ea1440239b601c6263a44fa69d",
           0x31F74, 0x310CC, 0x375F4, 0x1572C, 0x15780, 0x69F70, 0x1D698),
    Loader("mtd15_appsbl_1.bin", "e8ff2fd025c19c760455b670c9726d070e665bf0d65e03e57d28de23bed9ffe0",
           0x30FE4, 0x3013C, 0x3655C, 0x155BC, 0x15610, 0x6725C, 0x1D058),
)


def check_compression(cpu: Uc, loader: Loader) -> None:
    """Trace the real dispatch decision, stopping before gunzip or error printing."""
    entry = BASE + loader.decompress
    for index, name in enumerate(("gzip", "lzma")):
        record = cpu.mem_read(BASE + loader.compression + 12 * index, 12)
        code, address, _ = struct.unpack("<III", record)
        if cpu.mem_read(address, len(name) + 1) != name.encode() + b"\0":
            raise RuntimeError(f"Unknown compression table in {loader.filename}")
        cpu.reg_write(UC_ARM_REG_R5, code)
        # r5 holds the compression ID after the status printf.
        cpu.emu_start(entry + 0x60, entry + 0x90, count=3)
        pc = cpu.reg_read(UC_ARM_REG_PC)
        if name == "gzip" and pc != entry + 0x90:
            raise RuntimeError("gzip did not reach gunzip")
        if name == "lzma":
            if pc != entry + 0xB0:
                raise RuntimeError("Unexpected LZMA branch")
            cpu.emu_start(pc, pc + 8, count=2)
            message = cpu.mem_read(cpu.reg_read(UC_ARM_REG_R0), 40)
            if not message.startswith(b"Unimplemented compression type"):
                raise RuntimeError("Expected unsupported compression diagnostic")
    print(loader.filename, "gzip accepted, LZMA unsupported")


def emulate(elf: bytes, loader: Loader, work: Path, parts: list[native.Partition]) -> None:
    """Supply only virtual sector reads and scratch allocation to the stock parser."""
    if hashlib.sha256(elf).hexdigest() != loader.sha256:
        raise ValueError(f"Unknown APPSBL revision for {loader.filename}")
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.mem_map(BASE, 0x100000)
    cpu.mem_write(BASE, elf)
    cpu.mem_map(DEVICE, 0x100000)
    cpu.mem_write(DEVICE + 16, struct.pack("<II", native.SECTORS, 512))
    cpu.mem_write(DEVICE + 100, struct.pack("<I", READ))

    def service(vm: Uc, pc: int, size: int, context: object) -> None:
        """Return synthetic hardware results without calling the host bootloader."""
        if pc == READ:
            sector = vm.reg_read(UC_ARM_REG_R1)
            count = vm.reg_read(UC_ARM_REG_R2)
            if count > 32 or sector + count > native.SECTORS:
                raise ValueError(f"Invalid read of {count} sectors at {sector}")
            with (work / "test.img").open("rb") as image:
                image.seek(sector * 512)
                vm.mem_write(vm.reg_read(UC_ARM_REG_R3), image.read(count * 512))
            vm.reg_write(UC_ARM_REG_R0, count)
        elif pc == BASE + loader.allocate:
            if vm.reg_read(UC_ARM_REG_R1) > 65536:
                raise ValueError("Unexpected GPT allocation")
            vm.reg_write(UC_ARM_REG_R0, HEAP)
        vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))

    for pc in (READ, BASE + loader.allocate, BASE + loader.release):
        cpu.hook_add(UC_HOOK_CODE, service, begin=pc, end=pc)

    check_compression(cpu, loader)
    for slot in (0, 1):
        cpu.reg_write(UC_ARM_REG_SP, STACK)
        cpu.reg_write(UC_ARM_REG_R0, slot)
        cpu.reg_write(UC_ARM_REG_R4, DEVICE)
        cpu.emu_start(BASE + loader.select, BASE + loader.formatted, count=5000000)
        if cpu.reg_read(UC_ARM_REG_PC) != BASE + loader.formatted:
            raise RuntimeError("Kernel read command was not generated")
        cmd = cpu.mem_read(STACK + 0xA8, 256).split(b"\0")[0].decode()
        kernel = parts[2 + 4 * slot]
        expected = f"mmc read 0x44000000 {kernel.start:#x} {kernel.size:#x}"
        if cmd.lower() != expected:
            raise RuntimeError(f"Expected {expected}, got {cmd}")
        root = parts[3 + 4 * slot]
        cpu.mem_write(DEVICE + 256, root.name.encode() + b"\0")
        cpu.reg_write(UC_ARM_REG_R0, DEVICE)
        cpu.reg_write(UC_ARM_REG_R1, DEVICE + 256)
        cpu.reg_write(UC_ARM_REG_R2, DEVICE + 512)
        cpu.reg_write(UC_ARM_REG_LR, READ + 4)
        cpu.emu_start(BASE + loader.lookup, READ + 4, count=5000000)
        guid = cpu.mem_read(DEVICE + 512 + 80, 36).decode()
        if cpu.reg_read(UC_ARM_REG_R0) or guid.lower() != str(root.guid):
            raise RuntimeError(f"{root.name} lookup failed")
        print(loader.filename, kernel.name, cmd, root.name, "PARTUUID OK")


if __name__ == "__main__":
    if sys.platform == "darwin" and sys.version_info >= (3, 14):
        raise SystemExit("Use the Linux ARM64 lab. Unicorn 2.1.4 crashed in mem_map on macOS with Python 3.14.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args()
    with zipfile.ZipFile(args.backup) as backup:
        for variant in native.VARIANTS:
            print(variant)
            with TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / "rom").touch()
                parts = native.layout(variant)
                native.create_disk(work, parts)
                for loader in LOADERS:
                    emulate(backup.read("nbg7815-backup/02_spi-nor/" + loader.filename),
                            loader, work, parts)
