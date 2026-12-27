"""Run the storage lab with firmware components from a locally built sysupgrade image."""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

import disk
import run


def extract(image: Path, inputs: Path) -> None:
    """Read only fixed storage paths from the root payload. Never execute them on the host."""
    built = inputs / "built"
    built.mkdir()
    with tarfile.open(image, "r:") as archive:
        root, = [item for item in archive if item.name.endswith("/root") and item.isfile()]
        squashfs = built / "root.img"
        squashfs.write_bytes(archive.extractfile(root).read())
    for name in ("lib/libfstools.so", "lib/libblkid-tiny.so", "sbin/block", "sbin/mount_root",
                 "lib/preinit/80_mount_root", "lib/upgrade/emmc.sh", "lib/nbg7815-direct",
                 "lib/nbg7815-merge.sh", "lib/preinit/79_nbg7815_guard", "lib/preinit/81_nbg7815_confirm",
                 "usr/sbin/nbg7815-extroot", "etc/init.d/nbg7815-finalize"):
        target = built / name
        target.parent.mkdir(parents=True, exist_ok=True)
        data = subprocess.check_output(["unsquashfs", "-cat", squashfs, name])
        if not data:
            raise ValueError(f"Empty firmware component: {name}")
        target.write_bytes(data)
        target.chmod(0o755)
    squashfs.unlink()


def exercise(image: Path, lab: Path) -> None:
    """Run on fresh copies of the input disks and retain only the QEMU logs."""
    with tempfile.TemporaryDirectory() as temp:
        inputs = Path(temp)
        for name in ("full", "disks", run.PREFIX + "kernel.bin", run.PREFIX + "targz-rootfs.tar.gz"):
            (inputs / name).symlink_to(lab / name)
        for package, _, _ in disk.PACKAGES:
            name = package + ".apk"
            (inputs / name).symlink_to(lab / name)
        extract(image, inputs)
        try:
            with tempfile.TemporaryDirectory() as work:
                disk.main(inputs, Path(work))
            with tempfile.TemporaryDirectory() as work:
                run.run(inputs, Path(work))
        finally:
            for log in inputs.glob("*.log"):
                shutil.copyfile(log, lab / log.name)


if __name__ == "__main__":
    exercise(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
