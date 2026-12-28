"""Build and boot a QEMU-only C installer using the release eMMC writer."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from uuid import UUID

import disk
import native
import run


def build(inputs: Path, work: Path, firmware: Path | None = None) -> Path:
    """Pack a disposable ARM64 initramfs. Use a marker kernel unless given the pinned factory-profile sysupgrade."""
    kernel = native.prepare(inputs, work)
    root = work / "root"
    disk.install_tools(inputs, root)
    for name in ("tmp", "proc", "dev", "sys"):
        (root / name).mkdir(exist_ok=True)
    shutil.copyfile(run.HERE / "installer_init", root / "init")
    (root / "init").chmod(0o755)
    shutil.copyfile(run.HERE.parents[1] / "openwrt/package/base-files/files/lib/upgrade/emmc.sh",
                    root / "lib/upgrade/emmc.sh")
    (root / "settings.tgz").write_bytes(native.settings_archive())
    if firmware is not None:
        run.checked(firmware, "3201f1ed05a6919838f58c6fec954d0c7be69bd6b94e64161d6c18cc747fa105")
        shutil.copyfile(firmware, root / "sysupgrade.tar")
    else:
        marker = work / "kernel"
        marker.write_bytes(b"QEMU-test-kernel".ljust(4096, b"\0"))
        with tarfile.open(root / "sysupgrade.tar", "w", format=tarfile.USTAR_FORMAT) as tar:
            directory = tarfile.TarInfo("sysupgrade-zyxel_nbg7815/")
            directory.type = tarfile.DIRTYPE
            directory.mode = 0o755
            tar.addfile(directory)
            tar.add(marker, "sysupgrade-zyxel_nbg7815/kernel")
            tar.add(work / "rom", "sysupgrade-zyxel_nbg7815/root")
    target = native.layout("C")
    with (root / "layout.gpt").open("w") as plan:
        plan.write("label: gpt\n")
        for part in target:
            plan.write(f'start={part.start},size={part.size},name="{part.name}"\n')
    source = run.HERE.parents[1] / "installer"
    shutil.copyfile(source / "factory", root / "factory")
    shutil.copyfile(source / "partitions", root / "etc/g5-partitions")
    for src, dst in (("layout.sh", "lib/g5-layout.sh"), ("write.sh", "write.sh")):
        script = (source / src).read_text().replace("mmcblk0p", "vda").replace("mmcblk0", "vda")
        (root / dst).write_text(script)
    platform = root / "lib/upgrade/platform.sh"
    shutil.copyfile(run.HERE.parents[1] / "openwrt/target/linux/qualcommax/ipq807x/base-files/lib/upgrade/platform.sh",
                    platform)
    subprocess.run(["patch", "-p1", "-i", source / "platform.patch"], cwd=root, check=True)
    platform.write_text(platform.read_text().replace("mmcblk0p", "vda"))
    pack(work)
    return kernel


def pack(work: Path) -> None:
    """Pack the guest after injecting a backup captured from a running test ROM."""
    root = work / "root"
    files = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
    with (work / "installer.cpio").open("wb") as stream:
        subprocess.run(["cpio", "-o", "-H", "newc"], input="\n".join(files) + "\n",
                       text=True, cwd=root, stdout=stream, check=True)


def install(kernel: Path, work: Path, phase: str) -> None:
    """Run the RAM-only writer with no host devices or network attached."""
    args = ["qemu-system-aarch64", "-machine", "virt", "-cpu", "cortex-a57", "-accel", "tcg",
            "-m", "1024", "-nographic", "-no-reboot", "-nic", "none", "-monitor", "none",
            "-kernel", kernel, "-initrd", "installer.cpio", "-append", f"console=ttyAMA0 lab={phase}",
            "-drive", "if=none,file=test.img,format=raw,id=disk",
            "-device", "virtio-blk-pci,drive=disk,serial=g5-install"]
    log = subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         timeout=90, check=True, text=True, errors="replace").stdout
    if "INSTALL done" not in log:
        raise RuntimeError(log[-2000:])
    print(phase, "writer OK", flush=True)


def check_slot(work: Path, slot: int) -> UUID:
    """Compare both components at their expected LBAs and return the root GUID."""
    parts = native.layout("C")
    with (work / "test.img").open("rb") as stream, tarfile.open(work / "root/sysupgrade.tar") as tar:
        for index, name in ((slot - 2, "kernel"), (slot - 1, "root")):
            part = parts[index]
            expected = tar.extractfile("sysupgrade-zyxel_nbg7815/" + name).read()
            stream.seek(part.start * 512)
            if len(expected) > part.size * 512 or stream.read(len(expected)) != expected:
                raise RuntimeError(f"Incorrect {part.name} payload")
        stream.seek(1024 + (slot - 1) * 128 + 16)
        return UUID(bytes_le=stream.read(16))


def copy_fixture(inputs: Path, image: Path) -> None:
    """Clone the sparse factory fixture without allocating the full eMMC size."""
    flag = "-c" if sys.platform == "darwin" else "--sparse=always"
    subprocess.run(["cp", flag, inputs / "full/g5-image/emmc.img", image], check=True)


def exercise(inputs: Path, work: Path, firmware: Path | None) -> None:
    """Check both slots, relocation, GPT stability and the native restore sequence."""
    kernel = build(inputs, work, firmware)
    image = work / "test.img"
    copy_fixture(inputs, image)
    preserved = (2, 5, 6, 9)
    with image.open("r+b") as stream:
        for slot in preserved:
            stream.seek(1024 + (slot - 1) * 128 + 32)
            start = int.from_bytes(stream.read(8), "little")
            stream.seek(start * 512)
            stream.write(bytes([slot]) * 512)
    for phase, slot in (("install", 4), ("upgrade", 8), ("clean", 4)):
        install(kernel, work, phase)
        with image.open("rb") as stream:
            table = stream.read(34 * 512)
            if phase == "install":
                initial = table
            elif table != initial:
                raise RuntimeError("GPT changed during upgrade")
            for number in preserved:
                stream.seek(native.layout("C")[number - 1].start * 512)
                if stream.read(512) != bytes([number]) * 512:
                    raise RuntimeError(f"p{number} relocation failed")
        if phase == "install":
            check_slot(work, 8)
        guid = check_slot(work, slot)
        print(phase, "payload OK", flush=True)
        if firmware:
            # A Qualcomm FIT cannot boot on the generic ARM virt machine.
            continue
        options = "fstools_partname_fallback_scan=1"
        if phase == "install":
            options += " lab_backup"
        log = native.boot(kernel, work, f"PARTUUID={guid}", options)
        if phase == "install":
            if "LAB archive begin" not in log or "LAB archive end" not in log:
                raise RuntimeError(log[-1600:])
            archive = log.split("LAB archive begin", 1)[1].split("LAB archive end", 1)[0]
            (work / "root/settings.tgz").write_bytes(bytes.fromhex(archive))
            pack(work)
        if ("/dev/vda1 /overlay " not in log or "NATIVE done" not in log or
                "NATIVE first" not in log or ("NATIVE restored" in log) != (phase == "upgrade")):
            raise RuntimeError(log[-1800:])
        print(phase, "boot OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--firmware", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        exercise(args.inputs.resolve(), Path(tmp), args.firmware)
