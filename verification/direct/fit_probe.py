"""Test the extracted installer cpio, adapting only board and virtio interfaces."""

import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import installer
import native
import run


def virtualize(source: Path, work: Path) -> None:
    """Replace hardware paths and console input on a throwaway copy of the FIT ramdisk."""
    root = work / "root"
    shutil.copytree(source, root, symlinks=True)
    for name in ("init", "lib/g5-layout.sh", "write.sh"):
        path = root / name
        script = path.read_text().replace("mmcblk0p", "vda").replace("mmcblk0", "vda")
        path.write_text(script)
    init = root / "init"
    script = init.read_text()
    start = script.index("trap ")
    end = script.index("mknod /dev/null")
    script = script[:start] + """trap 'sync; busybox poweroff -f' EXIT
set -e
[ "$(cat /sys/block/vda/serial)" = g5-install ]
""" + script[end:]
    script = script.replace("read -r answer", 'answer="$(cat /answer)"')
    init.write_text(script)


def probe(work: Path, kernel: Path, *, consent: bool) -> str:
    """Boot the QEMU guest once and return the console for assertions."""
    root = work / "root"
    (root / "answer").write_text("ERASE-NBG7815-C" if consent else "cancel")
    files = sorted(str(path.relative_to(root)) for path in root.rglob("*"))
    with (work / "test.cpio").open("wb") as stream:
        subprocess.run(["cpio", "-o", "-H", "newc"], input="\n".join(files) + "\n",
                       text=True, cwd=root, stdout=stream, check=True)
    args = ["qemu-system-aarch64", "-machine", "virt", "-cpu", "cortex-a57", "-accel", "tcg",
            "-m", "1024", "-nographic", "-no-reboot", "-nic", "none", "-monitor", "none",
            "-kernel", kernel, "-initrd", "test.cpio", "-append", "console=ttyAMA0",
            "-drive", "if=none,file=test.img,format=raw,id=disk",
            "-device", "virtio-blk-pci,drive=disk,serial=g5-install"]
    return subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=150, check=True, text=True, errors="replace").stdout


def test_fit(inputs: Path, source: Path, work: Path) -> None:
    """Check cancellation, factory migration, reinstallation and rejection of old p10."""
    kernel = run.checked(inputs / (run.PREFIX + "kernel.bin"),
                         "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711")
    virtualize(source, work)
    image = work / "test.img"
    installer.copy_fixture(inputs, image)
    before = installer.disk.digest_range(image, 0, 16418)
    log = probe(work, kernel, consent=False)
    if "Type ERASE" not in log or "INSTALL wrote" in log or installer.disk.digest_range(image, 0, 16418) != before:
        raise RuntimeError(log[-1600:])
    print("Factory cancellation OK", flush=True)
    for mode in ("factory", "existing"):
        log = probe(work, kernel, consent=True)
        if f"current layout: {mode}" not in log or "Installation verified" not in log:
            raise RuntimeError(log[-1600:])
        for slot in (4, 8):
            installer.check_slot(work, slot)
        table = installer.disk.digest_range(image, 0, 34)
        if mode == "factory":
            initial = table
        elif table != initial:
            raise RuntimeError("Reinstallation changed GPT")
        print(mode, "both slots OK", flush=True)
    image.unlink()
    (work / "rom").touch()
    parts = native.layout("B")
    parts[0] = native.Partition("rootfs_data", 34, 16384, parts[0].guid)
    parts[-1] = native.Partition("nbg", parts[-1].start, parts[-1].size, parts[-1].guid)
    native.create_disk(work, parts)
    log = probe(work, kernel, consent=True)
    if "Unsupported GPT" not in log or "INSTALL wrote" in log:
        raise RuntimeError(log[-1600:])
    print("Legacy p10 rejected", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("extracted", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        test_fit(args.inputs.resolve(), args.extracted.resolve(), Path(tmp))
