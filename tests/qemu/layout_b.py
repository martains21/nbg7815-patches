"""Boot the B installer SquashFS with virtio emulating the NBG7815 eMMC."""

import argparse
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
from tempfile import TemporaryDirectory

import disk
import native
import run
import stock


def pack(root: Path, output: Path) -> None:
    """Recreate the guest console device without host privileges."""
    subprocess.run(["mksquashfs", root, output, "-all-root", "-no-xattrs", "-noappend",
                    "-comp", "xz", "-b", "256k", "-quiet", "-no-progress",
                    "-p", "dev/console c 600 0 0 5 1"], check=True)


def prepare(work: Path, image: Path) -> bytes:
    """Replace board discovery and eMMC paths only in the throwaway guest."""
    with tarfile.open(image) as archive:
        rom = work / "outer"
        rom.write_bytes(archive.extractfile("sysupgrade-zyxel_nbg7815/root").read())
    root = work / "root"
    subprocess.run(["unsquashfs", "-no-progress", "-no-xattrs", "-d", root, rom,
                    "bin", "etc", "lib", "usr", "sbin"], check=True, stdout=subprocess.DEVNULL)
    for name in ("tmp", "sys", "proc", "dev"):
        (root / name).mkdir()
    for name in ("sbin/init", "etc/install", "lib/g5-layout.sh"):
        path = root / name
        script = path.read_text().replace("mmcblk0p", "vda").replace("mmcblk0", "vda")
        script = script.replace("while :; do sleep 60; done", "/bin/busybox poweroff -f")
        script = script.replace("set -e\n", "set -ex\n")
        if name == "etc/install":
            start = script.index('[ "$(tr')
            end = script.index('for path in', start)
            script = script[:start] + '[ "$(cat /sys/block/vda/serial)" = g5-native ]\n' + script[end:]
            for marker, phase in (("g5_matches /etc/g5-partitions", "gpt"),
                                  ('dd if=/etc/system.img of="$slot"', "reset")):
                if script.count(marker) != 1:
                    raise ValueError(f"Unknown {phase} boundary")
                stop = (f'if grep -qw lab_stop={phase} /proc/cmdline; then\n'
                        f'    echo "LAB stopped after {phase}"\n'
                        '    /bin/busybox poweroff -f\nfi\n')
                script = script.replace(marker, stop + marker)
        path.write_text(script)
    pack(root, work / "rom")
    return (root / "etc/system.img").read_bytes()


def exercise(kernel: Path, work: Path, payload: bytes, variant: str, slot: int,
             *, factory_disk: Path | None = None, saved: bool = False) -> None:
    """Check that the chosen root changes, the opposite slot and p1 survive, and GPT matches B."""
    parts = stock.layout("factory" if variant == "unknown" else variant)
    if variant == "unknown":
        parts[9] = native.Partition("unexpected", parts[9].start, parts[9].size, parts[9].guid)
    native.create_disk(work, parts)
    image = work / "test.img"
    target = parts[slot - 1]
    opposite = parts[7 if slot == 4 else 3]
    with image.open("r+b") as stream:
        if factory_disk:
            # Import only GPT sectors from a private sparse fixture, never user data.
            with factory_disk.open("rb") as source:
                for offset, size in ((0, 34), (native.END, 33)):
                    source.seek(offset * 512)
                    stream.seek(offset * 512)
                    stream.write(source.read(size * 512))
        if saved:
            used = struct.unpack_from("<Q", (work / "rom").read_bytes(), 40)[0]
            stream.seek(target.start * 512 + ((used + 65535) & ~65535))
            stream.write(native.settings_archive())
        for index in (0, 9):
            stream.seek(parts[index].start * 512)
            stream.write(b"X" * 4096)
        stream.seek(0)
        header = stream.read(34 * 512)
    before = disk.digest_range(image, 0, 307242)
    other = disk.digest_range(image, opposite.start, opposite.start + opposite.size)
    if variant == "factory" and slot == 4 and not saved and not factory_disk:
        # Interrupt only after synced writes, never claim to simulate torn sectors.
        for phase in ("gpt", "reset"):
            log = native.boot(kernel, work, "/dev/vda4", f"lab_stop={phase}")
            if f"LAB stopped after {phase}" not in log or "installation verified" in log:
                raise RuntimeError(log[-1850:])
            print("Interrupted after", phase, flush=True)
    log = native.boot(kernel, work, f"/dev/vda{slot}", "")
    if saved or variant == "unknown":
        if "Layout B installation stopped" not in log or disk.digest_range(image, 0, 307242) != before:
            raise RuntimeError(log[-1850:])
        image.unlink()
        print("Saved settings" if saved else variant, "blocked before migration", flush=True)
        return
    if "Layout B installation verified" not in log:
        raise RuntimeError(log[-1850:])
    if disk.digest_range(image, opposite.start, opposite.start + opposite.size) != other:
        raise RuntimeError("Other rootfs changed")
    with image.open("rb") as stream:
        for offset, expected in ((target.start * 512, payload), (34 * 512, b"X" * 4096),
                                 (307234 * 512, bytes(4096))):
            stream.seek(offset)
            if stream.read(len(expected)) != expected:
                raise RuntimeError(f"Mismatch at byte {offset}")
        for i, part in enumerate(native.layout("B")):
            offset = 1024 + i * 128
            stream.seek(offset)
            entry = stream.read(128)
            start, end = struct.unpack_from("<QQ", entry, 32)
            if (start, end - start + 1, entry[56:].decode("utf-16le").rstrip("\0")) != (part.start, part.size, part.name):
                raise RuntimeError(f"Unexpected GPT entry {i+1}")
            if entry[16:32] != header[offset + 16:offset + 32]:
                raise RuntimeError("Partition GUID changed")
    image.unlink()
    print(variant, slot, "RAM pivot, B layout, payload and GUIDs OK", flush=True)


def prepare_system(inputs: Path, work: Path, payload: bytes) -> None:
    """Pack B userspace with the ARM64 virt kernel modules and preinit probe."""
    root = work / "root"
    system = work / "system.img"
    system.write_bytes(payload)
    subprocess.run(["unsquashfs", "-no-progress", "-no-xattrs", "-d", root, "-excludes",
                    system, "dev/console", "lib/modules", "etc/modules-boot.d", "etc/modules.d"],
                   check=True, stdout=subprocess.DEVNULL)
    archive = run.checked(inputs / (run.PREFIX + "targz-rootfs.tar.gz"),
                          "a9214c87714e1f7ba3aee316b4bf3d6a04ceb11cb3af27f88d2497cad12b26be")
    with tarfile.open(archive) as tar:
        modules = [m for m in tar if m.name.startswith(("./lib/modules/", "./etc/modules-boot.d/", "./etc/modules.d/"))]
        tar.extractall(root, members=modules, filter="fully_trusted")
    hooks = root / "lib/preinit"
    (hooks / "03_lab_board").write_text(
        "lab_board() { mkdir -p /tmp/sysinfo; echo zyxel,nbg7815 >/tmp/sysinfo/board_name; }\n"
        "boot_hook_add preinit_main lab_board\n")
    shutil.copyfile(run.HERE / "native_probe", hooks / "83_native_probe")
    pack(root, work / "rom")


def boot_system(inputs: Path, kernel: Path, payload: bytes) -> None:
    """Boot the installed userspace with matching virt modules and a readout hook."""
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare_system(inputs, work, payload)
        parts = native.layout("B")
        native.create_disk(work, parts)
        extra = work / "extra"
        extra.mkdir()
        (extra / "rom").touch()
        native.create_disk(extra, native.layout("B"))
        before = disk.digest_range(extra / "test.img", 307234, 307362)
        for slot, expected, usb in ((4, "first", False), (4, "restart", True), (8, "restart", True)):
            log = native.boot(kernel, work, f"PARTUUID={parts[slot - 1].guid}",
                              "fstools_partname_fallback_scan=1", extra_disk=usb)
            data = "vdb10" if usb else "vda10"
            if (f"/dev/{data} /overlay f2fs rw," not in log or f"NATIVE {expected}" not in log
                    or "NATIVE done" not in log):
                raise RuntimeError(log[-1700:])
            print("B", slot, expected, data, "F2FS OK", flush=True)
        if disk.digest_range(extra / "test.img", 307234, 307362) != before:
            raise RuntimeError("Unexpected write to the extra disk")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("image", type=Path)
    parser.add_argument("--factory-disk", type=Path)
    parser.add_argument("--system-only", action="store_true")
    args = parser.parse_args()
    kernel = run.checked(args.inputs.resolve() / (run.PREFIX + "kernel.bin"),
                         "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        payload = prepare(work, args.image)
        boot_system(args.inputs.resolve(), kernel, payload)
        if args.system_only:
            raise SystemExit(0)
        if args.factory_disk:
            exercise(kernel, work, payload, "factory", 4, factory_disk=args.factory_disk)
        exercise(kernel, work, payload, "factory", 4, saved=True)
        exercise(kernel, work, payload, "unknown", 8)
        for variant in ("factory", "merged", "B"):
            for slot in (4, 8):
                exercise(kernel, work, payload, variant, slot)
