"""Test OpenWrt's actual restore order on private ARM64 disks. Never attach a host device."""

import gzip
import hashlib
import io
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
PREFIX = "openwrt-25.12.7-armsr-armv8-generic-"


def checked(path: Path, digest: str) -> Path:
    """Require the exact lab inputs from OpenWrt 25.12.7."""
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path.name}")
    return path


def build_rom(inputs: Path, work: Path) -> int:
    """Package the two pinned block-mount ELF files and lab probes into SquashFS."""
    root = work / "root"
    root.mkdir()
    archive = checked(inputs / (PREFIX + "targz-rootfs.tar.gz"),
                      "a9214c87714e1f7ba3aee316b4bf3d6a04ceb11cb3af27f88d2497cad12b26be")
    subprocess.run(["tar", "-xzf", archive, "-C", root], check=True)
    package = checked(inputs / "block-mount-2026.05.23~16718b6e-r1.apk",
                      "f553777e88ff67b2b13031f21ee2488ed21efe0f2391c86e03adec33282411b6")
    # These are ADB data records within this exact hash-checked package.
    adb = zlib.decompress(package.read_bytes()[4:], -15)
    for offset, name in ((3064, "lib/libblkid-tiny.so"), (27968, "usr/lib/lab/block")):
        size = struct.unpack_from("<I", adb, offset)[0] & 0x3fffffff
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(adb[offset + 12:offset + size])
        target.chmod(0o755)
    shutil.copyfile(HERE / "block", root / "sbin/block")
    (root / "sbin/block").chmod(0o755)
    shutil.copyfile(HERE / "81_lab", root / "lib/preinit/81_lab")
    rom = work / "rom"
    subprocess.run(["mksquashfs", root, rom, "-all-root", "-no-xattrs", "-noappend",
                    "-comp", "xz", "-b", "256K", "-quiet", "-no-progress"], check=True)
    used = struct.unpack_from("<Q", rom.read_bytes(), 40)[0]
    return (used + 65535) & ~65535


def flash(work: Path, offset: int, save: bool) -> None:
    """Model the result of emmc.sh on a freshly written rootfs slot."""
    with (work / "slot.img").open("wb") as disk:
        disk.write((work / "rom").read_bytes())
        disk.seek(offset)
        if save:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as archive:
                item = tarfile.TarInfo("etc/g5-check")
                item.size = 8
                archive.addfile(item, io.BytesIO(b"restored"))
            disk.write(gzip.compress(buf.getvalue()))
        disk.truncate(80 * 1024 * 1024)


def boot(kernel: Path, work: Path, case: str) -> str:
    """Boot offline and require a completed preinit probe."""
    args = ["qemu-system-aarch64", "-machine", "virt", "-cpu", "cortex-a57", "-accel", "tcg",
            "-m", "512", "-nographic", "-no-reboot", "-nic", "none", "-monitor", "none",
            "-kernel", kernel, "-append",
            f"console=ttyAMA0 root=/dev/vda rootfstype=squashfs rootwait ro fstools_ignore_partname=1 {case}"]
    for disk in (["slot"] if case in ("fallback", "lost") else ["slot", "data"]):
        args.extend(["-drive", f"if=none,file={disk}.img,format=raw,id={disk}",
                     "-device", f"virtio-blk-pci,drive={disk},serial=g5-lab-{disk}"])
    log = subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         timeout=90, check=True).stdout.decode(errors="replace")
    if "LAB done" not in log or "LAB missing retired file" in log:
        raise RuntimeError(log[-1800:])
    return log


def run(inputs: Path, work: Path) -> None:
    """Compare baseline, restore, reboot, unsafe reuse, fresh installation and fallback."""
    kernel = checked(inputs / (PREFIX + "kernel.bin"),
                     "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711")
    offset = build_rom(inputs, work)
    for case in ("baseline", "upgrade", "restart", "lost", "reuse", "rotate", "reset", "clean", "fallback"):
        if case not in ("restart", "lost"):
            flash(work, offset, case not in ("clean", "reuse", "reset"))
        if case not in ("restart", "lost", "reuse", "rotate", "reset"):
            shutil.copyfile(inputs / "disks/empty.img", work / "data.img")
        log = boot(kernel, work, case)
        external = case not in ("baseline", "fallback", "lost")
        source = "/dev/vdb" if external else "/dev/loop0"
        value = "" if case in ("clean", "lost", "reset") else "restored"
        expected = f"LAB root={value} upper={value} data=" + ("data-kept" if external else "")
        if (f"{source} /overlay ext4 rw" not in log or expected not in log or
                log.count("- config restore -") != int(case in ("baseline", "upgrade", "rotate", "fallback")) or
                ("LAB old upper visible" in log) != (case in ("upgrade", "restart", "reuse")) or
                ("LAB second probe" in log) != (case not in ("baseline", "restart", "lost"))):
            raise RuntimeError(f"{case}: unexpected boot result\n{log[-1800:]}")
        print(case, source, expected, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp))
