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


BLOCKED = {"stale": "Already attempted", "lost": "Missing lab disk", "fallback": "Missing lab disk",
           "interrupted": "Incomplete installation", "badarchive": "Invalid archive",
           "extractfail": "Archive extraction failed", "missing": "Missing selector"}


def checked(path: Path, digest: str) -> Path:
    """Require the exact lab inputs from OpenWrt 25.12.7."""
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path.name}")
    return path


def unpack_rom(inputs: Path, work: Path) -> Path:
    """Package the two pinned block-mount ELF files and lab probes into SquashFS."""
    root = work / "root"
    root.mkdir()
    archive = checked(inputs / (PREFIX + "targz-rootfs.tar.gz"),
                      "a9214c87714e1f7ba3aee316b4bf3d6a04ceb11cb3af27f88d2497cad12b26be")
    subprocess.run(["tar", "-xzf", archive, "-C", root], check=True)
    if (inputs / "built").is_dir():
        shutil.copytree(inputs / "built", root, dirs_exist_ok=True)
        return root
    package = checked(inputs / "block-mount-2026.05.23~16718b6e-r1.apk",
                      "f553777e88ff67b2b13031f21ee2488ed21efe0f2391c86e03adec33282411b6")
    # These are ADB data records within this exact hash-checked package.
    adb = zlib.decompress(package.read_bytes()[4:], -15)
    for offset, name in ((3064, "lib/libblkid-tiny.so"), (27968, "sbin/block")):
        size = struct.unpack_from("<I", adb, offset)[0] & 0x3fffffff
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(adb[offset + 12:offset + size])
        target.chmod(0o755)
    repo = HERE.parents[1]
    shutil.copyfile(inputs / "libfstools.so", root / "lib/libfstools.so")
    subprocess.run(["patch", "-p4", "-i", repo / "patches/storage-restore.patch"], cwd=root, check=True)
    storage = repo / "modules/storage"
    shutil.copytree(storage / "lib", root / "lib", dirs_exist_ok=True)
    for name in ("usr/sbin/nbg7815-extroot", "etc/init.d/nbg7815-finalize"):
        shutil.copyfile(storage / name, root / name)
        (root / name).chmod(0o755)
    shutil.copyfile(repo / "openwrt/package/base-files/files/lib/upgrade/emmc.sh", root / "lib/upgrade/emmc.sh")
    return root


def build_rom(inputs: Path, work: Path) -> int:
    """Prepare the failure-injection lab on two independent disks."""
    root = unpack_rom(inputs, work)
    helper = Path("usr/sbin/nbg7815-extroot")
    source = (root / helper).read_text()
    start = source.index("detect_target()")
    end = source.index("check_target()")
    source = source[:start] + """detect_target() {
    [ "$(cat /sys/block/vdb/serial)" = g5-lab-data ] || fail "Missing lab disk"
    dev=/dev/vdb
    merged=1
    if grep -Eqw "factory|stale|freshfactory" /proc/cmdline; then merged=0; fi
    uuid=$(blkid -p -s UUID -o value "$dev")
}
""" + source[end:]
    source = source.replace("/dev/root)", "/dev/root|/dev/vda)")
    source = source.replace("cat /sys/block/mmcblk0/device/type", "echo MMC")
    source = source.replace("mode=${1:-}", """# The lab disk has the final size. Linux tests exercise GPT separately.
sfdisk() { [ "$1" = --verify ]; }
resize2fs() { echo "LAB resize" >/dev/console; }
if grep -qw missing /proc/cmdline; then
    rm /tmp/overlay/etc/config/fstab
fi
mode=${1:-}""")
    (root / helper).write_text(source)
    (root / helper).chmod(0o755)
    # Use the firmware's persistent guard and reboot. The lab has no GPT.
    merge = root / "lib/nbg7815-merge.sh"
    library = merge.read_text()
    merge.write_text(library[:library.index("g5_merge_factory()")] + """g5_merge_factory() {
    umount "$tmp"
    mounted=0
    g5_arm_resize "$tmp"
    echo "LAB reboot" >/dev/console
""" + library[library.index("	reboot -f"):])
    hooks = root / "lib/preinit"
    guard = hooks / "79_nbg7815_guard"
    guard.write_text(guard.read_text().replace("/dev/mmcblk0p10", "/dev/vdb").replace(
        "while :; do sleep 60; done", "echo 'LAB blocked' >/dev/console; poweroff -f"))
    (hooks / "78_lab").write_text("""lab_board() {
    mkdir -p /tmp/sysinfo
    echo zyxel,nbg7815 >/tmp/sysinfo/board_name
}
boot_hook_add preinit_main lab_board
""")
    shutil.copyfile(HERE / "81_lab", hooks / "81_zlab")
    return pack_rom(root, work)


def pack_rom(root: Path, work: Path) -> int:
    """Return the aligned byte offset behind the SquashFS."""
    rom = work / "rom"
    subprocess.run(["mksquashfs", root, rom, "-all-root", "-no-xattrs", "-noappend",
                    "-comp", "xz", "-b", "256K", "-quiet", "-no-progress"], check=True)
    used = struct.unpack_from("<Q", rom.read_bytes(), 40)[0]
    return (used + 65535) & ~65535


def flash(work: Path, offset: int, case: str) -> None:
    """Model the result of emmc.sh on a freshly written rootfs slot."""
    with (work / "slot.img").open("wb") as disk:
        disk.write((work / "rom").read_bytes())
        disk.seek(offset)
        if case not in ("clean", "reset", "freshfactory"):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as archive:
                item = tarfile.TarInfo("etc/passwd/child" if case == "extractfail" else "etc/g5-check")
                item.size = 8
                archive.addfile(item, io.BytesIO(b"restored"))
            disk.write(gzip.compress(b"broken" if case == "badarchive" else buf.getvalue()))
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
    if case in ("factory", "freshfactory"):
        if log.count("LAB reboot") != 1 or "- config restore -" in log or "LAB done" in log:
            raise RuntimeError(log[-1800:])
        return log
    if "LAB reboot" in log:
        raise RuntimeError(f"{case}: repeated reboot")
    if case in BLOCKED:
        if ("LAB blocked" in log and BLOCKED[case] in log and "LAB done" not in log and
                log.count("- config restore -") == int(case == "extractfail")):
            return log
        raise RuntimeError(f"{case}: unexpected failure mode\n{log[-1800:]}")
    if "LAB done" not in log or "LAB missing retired file" in log:
        raise RuntimeError(log[-1800:])
    return log


def run(inputs: Path, work: Path) -> None:
    """Check restore, reboot, rotation, fresh installation and fallback."""
    kernel = checked(inputs / (PREFIX + "kernel.bin"),
                     "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711")
    offset = build_rom(inputs, work)
    for case in ("factory", "stale", "resume", "steady", "freshfactory", "freshresume", "upgrade", "restart", "lost", "rotate", "reset", "clean", "interrupted",
                 "missing", "fallback", "badarchive", "extractfail"):
        if case not in ("stale", "resume", "steady", "freshresume", "restart", "lost", "interrupted", "missing"):
            flash(work, offset, case)
        if case not in ("stale", "resume", "steady", "freshresume", "restart", "lost", "rotate", "reset", "interrupted", "missing"):
            shutil.copyfile(inputs / "disks/empty.img", work / "data.img")
        if case in ("factory", "freshfactory", "stale"):
            slot = work / "slot.img"
            before = hashlib.sha256(slot.read_bytes()).digest()
            boot(kernel, work, case)
            if before != hashlib.sha256(slot.read_bytes()).digest():
                raise RuntimeError(f"{case}: slot changed before mount")
            print(case, "blocked" if case == "stale" else "one reboot", "slot preserved", flush=True)
            continue
        log = boot(kernel, work, case)
        if case in BLOCKED:
            print(case, "blocked", flush=True)
            continue
        source = "/dev/vdb"
        value = "" if case in ("clean", "reset", "freshresume") else "restored"
        expected = f"LAB root={value} upper={value} data=data-kept"
        if (f"{source} /overlay ext4 rw" not in log or expected not in log or
                log.count("- config restore -") != int(case in ("resume", "upgrade", "rotate")) or
                log.count("LAB resize") != int(case in ("resume", "freshresume")) or
                ("LAB old upper visible" in log) != (case in ("upgrade", "restart"))):
            raise RuntimeError(f"{case}: unexpected boot result\n{log[-1800:]}")
        print(case, source, expected, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp))
