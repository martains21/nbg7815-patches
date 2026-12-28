"""Boot both slots on a single private GPT image. Never attach a host device."""
import hashlib
import re
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

import run

PACKAGES = (
    ("libncurses6-6.4-r3", "usr/lib/libncursesw.so.6", "4590800f8c0209a723c2cce150144e264461996885b7f1f82581f32b3f342637"),
    ("sfdisk-2.41.5-r1", "usr/sbin/sfdisk", "e9917048f0cb21754ef472638e9a984f311dc763adc77f44301a324d72c7f936"),
    ("resize2fs-1.47.3-r1", "usr/sbin/resize2fs", "5983d81103429fd1a7db54cbf4304d01b86d235cfe73f1cbd163fede2f25a1f3"),
    ("tune2fs-1.47.3-r1", "usr/sbin/tune2fs", "dc74cab925a8657984b712335da108c691d17f1c168c60d9ab7b3ad783be53b3"),
    ("libfdisk1-2.41.5-r1", "usr/lib/libfdisk.so.1", "aad83fe28ebfe0b82c6b88a7745f44afabdfbd13084ced39cac505df7fd696d7"),
)
SLOT4 = 30754


def install_tools(inputs: Path, root: Path, *, filesystem_tools: bool = True) -> None:
    """Extract the pinned ARM64 disk utilities into a private guest filesystem."""
    for package, target, digest in PACKAGES:
        if not filesystem_tools and target in ("usr/sbin/resize2fs", "usr/sbin/tune2fs"):
            continue
        apk = run.checked(inputs / (package + ".apk"), digest)
        data = zlib.decompress(apk.read_bytes()[4:], -15)
        start = 94428 if package.startswith("libncurses") else data.index(b"\x7fELF")
        size = struct.unpack_from("<I", data, start - 12)[0] & 0x3fffffff
        (root / target).write_bytes(data[start:start + size - 12])
        (root / target).chmod(0o755)


def prepare(inputs: Path, work: Path) -> int:
    """Install official ARM64 utilities and adapt eMMC naming to virtio."""
    root = run.unpack_rom(inputs, work)
    install_tools(inputs, root)
    # ARM SystemReady moves config from its EFI partition. IPQ807x has no such hook.
    (root / "lib/preinit/79_move_config").unlink()
    for name in ("usr/sbin/nbg7815-extroot", "lib/nbg7815-merge.sh", "lib/preinit/79_nbg7815_guard",
                 "etc/init.d/nbg7815-finalize"):
        source = (root / name).read_text().replace("mmcblk0p", "vda").replace("mmcblk0", "vda")
        source = source.replace('${disk}p', '${disk}').replace('cat /sys/block/vda/device/type', 'echo MMC')
        source = source.replace('"$disk"p*', '"$disk"[0-9]*')
        (root / name).write_text(source)
        (root / name).chmod(0o755)
    (root / "etc/rc.d/S99nbg7815-finalize").symlink_to("../init.d/nbg7815-finalize")
    (root / "lib/preinit/78_lab").write_text("""lab_board() {
    mkdir -p /tmp/sysinfo
    echo zyxel,nbg7815 >/tmp/sysinfo/board_name
}
boot_hook_add preinit_main lab_board
""")
    guard = root / "lib/preinit/79_nbg7815_guard"
    guard.write_text(guard.read_text().replace("while :; do sleep 60; done", "poweroff -f"))
    probe = root / "etc/rc.d/S99zzlab"
    probe.write_text((run.HERE / "S99zzlab").read_text())
    probe.chmod(0o755)
    return run.pack_rom(root, work)


def boot(inputs: Path, work: Path, slot: int, name: str, blocks: int) -> str:
    """Boot the disposable disk to reboot or shutdown with bounded runtime."""
    kernel = run.checked(inputs / (run.PREFIX + "kernel.bin"),
                         "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711")
    # QEMU supplies its own DT. Forward the board patch's actual boot argument.
    patch = run.HERE.parents[1] / "patches/storage-rootdisk.patch"
    option, = re.findall(r'bootargs-append = " ([^"]+)"', patch.read_text())
    cmdline = (f"console=ttyAMA0 root=/dev/vda{slot} rootfstype=squashfs rootwait ro "
               f"{option} lab_blocks={blocks} {name}")
    args = ["qemu-system-aarch64", "-machine", "virt", "-cpu", "cortex-a57", "-accel", "tcg",
            "-m", "1024", "-nographic", "-no-reboot", "-nic", "none", "-monitor", "none",
            "-kernel", kernel, "-append", cmdline,
            "-drive", "if=none,file=test.img,format=raw,id=disk", "-device", "virtio-blk-pci,drive=disk,serial=g5-lab-gpt"]
    log = inputs / (name + "-gpt.log")
    with log.open("wb") as stream:
        subprocess.run(args, cwd=work, stdout=stream, stderr=subprocess.STDOUT, timeout=145, check=True)
    return log.read_text(errors="replace")


def digest_range(image: Path, start: int, end: int) -> bytes:
    """Hash a half-open range of 512-byte sectors on the private disk."""
    with image.open("rb") as stream:
        stream.seek(start * 512)
        return hashlib.sha256(stream.read((end - start) * 512)).digest()


def check_boot(name: str, log: str) -> None:
    """Require one GPT reboot and check each subsequent boot through S99."""
    if "NBG7815 storage:" in log or "Kernel panic" in log:
        raise RuntimeError(f"{name}: boot stopped")
    if log.count("reboot: Restarting system") != int(name == "disk-merge"):
        raise RuntimeError(f"{name}: wrong reboot count")
    if log.count("- config restore -") != int(name in ("disk-resume", "disk-update")):
        raise RuntimeError(f"{name}: wrong archive extraction count")
    if log.count("Resizing the filesystem on /dev/vda10") != int(name == "disk-resume"):
        raise RuntimeError(f"{name}: unexpected resize count")
    if name == "disk-merge":
        return
    root = "restored" if name in ("disk-resume", "disk-normal") else ""
    saved = "from-slot4" if name == "disk-update" else ""
    expected = f"LAB root={root} data=retained saved={saved}"
    if (expected not in log.splitlines() or "/dev/vda10 /overlay ext4 rw" not in log
            or "LAB finalized" not in log or not re.search(r"Block count:\s+887287\b", log)):
        raise RuntimeError(f"{name}: wrong persistent state")
    if name == "disk-normal" and "LAB wrote slot 8" not in log:
        raise RuntimeError("Missing upgrade to slot 8")
    if name == "disk-update" and "LAB wrote slot 4" not in log:
        raise RuntimeError("Missing clean install to slot 4")


def main(inputs: Path, work: Path) -> None:
    """Exercise factory conversion, normal boots and cross-slot upgrades."""
    offset = prepare(inputs, work)
    image = work / "test.img"
    subprocess.run(["cp", "-c" if sys.platform == "darwin" else "--sparse=always",
                    inputs / "full/g5-image/emmc.img", image], check=True)
    run.flash(work, offset, "upgrade")
    with image.open("r+b") as output:
        output.seek(SLOT4 * 512)
        output.write((work / "slot.img").read_bytes()[:60 * 1024**2])
    backup = digest_range(image, 34, 16418)
    slots = digest_range(image, 34, 307234)
    for name, slot in (("disk-merge", 4), ("disk-resume", 4), ("disk-normal", 4),
                       ("disk-update", 8), ("disk-clean", 4)):
        log = boot(inputs, work, slot, name, offset // 65536)
        check_boot(name, log)
        if digest_range(image, 34, 16418) != backup:
            raise RuntimeError(f"{name}: backup partition changed")
        if name == "disk-merge":
            if digest_range(image, 34, 307234) != slots:
                raise RuntimeError("Factory conversion changed p1–p9")
            gpt = digest_range(image, 0, 34)
        elif digest_range(image, 0, 34) != gpt:
            raise RuntimeError(f"{name}: GPT changed again")
        print(name, "OK", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(Path(sys.argv[1]).resolve(), Path(temp))
