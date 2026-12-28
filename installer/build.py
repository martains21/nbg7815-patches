"""Build a UART-only NBG7815 layout C evaluation FIT from pinned 25.12.7 inputs."""

import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "tests/qemu"))
import disk
import run


def fit(work: Path, output: Path, *, installer: bool) -> None:
    """Wrap the official kernel and the appropriate DTB with OpenWrt's FIT recipe."""
    its = work / "image.its"
    dtb = work / ("original.dtb" if installer else "system.dtb")
    args = ["sh", REPO / "openwrt/scripts/mkits.sh", "-A", "arm64", "-C", "gzip",
            "-a", "0x41000000", "-e", "0x41000000", "-v", "6.12.122",
            "-D", "zyxel_nbg7815", "-c", "config@nbg7815", "-o", its,
            "-k", work / "Image.gz", "-d", dtb]
    if installer:
        args.extend(["-i", work / "installer.cpio"])
    subprocess.run(args, check=True)
    subprocess.run(["mkimage", "-f", its, output], check=True)
    components = [work / "Image.gz", dtb]
    if installer:
        components.insert(1, work / "installer.cpio")
    for i, original in enumerate(components):
        check = work / "check"
        subprocess.run(["dumpimage", "-T", "flat_dt", "-p", str(i), "-o", check, output], check=True)
        if original.read_bytes() != check.read_bytes():
            raise ValueError(f"FIT payload mismatch: {original.name}")


def payload(work: Path, firmware: Path, *, layout_b: bool = False) -> None:
    """Rebuild the layout-specific slot components for a private initial-install archive."""
    run.checked(firmware, "3201f1ed05a6919838f58c6fec954d0c7be69bd6b94e64161d6c18cc747fa105")
    with tarfile.open(firmware) as tar:
        for name in ("kernel", "root"):
            (work / name).write_bytes(tar.extractfile("sysupgrade-zyxel_nbg7815/" + name).read())
    for i, filename in enumerate(("Image.gz", "original.dtb")):
        subprocess.run(["dumpimage", "-T", "flat_dt", "-p", str(i), "-o", work / filename,
                        work / "kernel"], check=True)
    dtb = work / "system.dtb"
    shutil.copyfile(work / "original.dtb", dtb)
    subprocess.run(["fdtput", "-t", "s", dtb, "/chosen", "bootargs-append",
                    " fstools_partname_fallback_scan=1"], check=True)
    # Do not fall through to an installed rootfs if the loader omits the ramdisk.
    subprocess.run(["fdtput", "-t", "s", work / "original.dtb", "/chosen", "bootargs-append",
                    " root=/dev/ram0"], check=True)
    fit(work, work / "kernel", installer=False)
    tree = work / "squash"
    subprocess.run(["unsquashfs", "-no-progress", "-d", tree, work / "root"], check=True)
    profile = HERE / "b" if layout_b else HERE
    patch = (HERE / "platform.patch").read_text()
    if layout_b:
        # Slot addresses are identical by number. Only the data partition differs.
        data = "EMMC_DATA_DEV=/dev/mmcblk0p1\n"
        if patch.count(data) != 1:
            raise ValueError("Unexpected eMMC data device in platform patch")
        patch = patch.replace(data, "EMMC_DATA_DEV=/dev/mmcblk0p10\n")
        patch = patch.replace("complete C partition layout", "complete B partition layout")
    subprocess.run(["patch", "-p1"], input=patch, text=True, cwd=tree, check=True)
    shutil.copyfile(HERE / "layout.sh", tree / "lib/g5-layout.sh")
    shutil.copyfile(profile / "partitions", tree / "etc/g5-partitions")
    subprocess.run(["mksquashfs", tree, work / "root", "-comp", "xz", "-b", "256k",
                    "-noappend", "-no-xattrs", "-no-progress", "-processors", "2"], check=True)
    with (work / "root").open("ab") as stream:
        stream.write(bytes(-stream.tell() % 65536))
    if layout_b:
        if (work / "kernel").stat().st_size > 6 * 1024**2 or (work / "root").stat().st_size >= 60 * 1024**2:
            raise ValueError("Factory slot capacity exceeded")
        return
    if (work / "kernel").stat().st_size > 16 * 1024**2 or (work / "root").stat().st_size > 128 * 1024**2:
        raise ValueError("Slot capacity exceeded")
    with tarfile.open(work / "sysupgrade.tar", "w", format=tarfile.USTAR_FORMAT) as tar:
        folder = tarfile.TarInfo("sysupgrade-zyxel_nbg7815/")
        folder.type = tarfile.DIRTYPE
        folder.mode = 0o755
        tar.addfile(folder)
        for name in ("kernel", "root"):
            tar.add(work / name, folder.name + name)


def tools(work: Path, inputs: Path) -> Path:
    """Extract the pinned ARM64 shell and disk utilities for either installer."""
    archive = run.checked(inputs / (run.PREFIX + "targz-rootfs.tar.gz"),
                          "a9214c87714e1f7ba3aee316b4bf3d6a04ceb11cb3af27f88d2497cad12b26be")
    root = work / "ram"
    root.mkdir()
    with tarfile.open(archive) as tar:
        files = [m for m in tar if m.name.startswith(("./bin/", "./usr/bin/", "./usr/lib/libblkid.so",
                 "./usr/lib/libuuid.so", "./usr/lib/libsmartcols.so", "./lib/libc.so", "./lib/ld-musl-",
                 "./lib/libgcc_s", "./lib/functions.sh", "./lib/upgrade/common.sh"))]
        tar.extractall(root, members=files, filter="fully_trusted")
    for path in ("etc", "dev", "tmp", "sys", "proc", "usr/sbin"):
        (root / path).mkdir(parents=True, exist_ok=True)
    disk.install_tools(inputs, root, filesystem_tools=False)
    return root


def ramdisk(work: Path, inputs: Path) -> None:
    """Pack the layout C installer and its checked payload."""
    root = tools(work, inputs)
    shutil.copyfile(REPO / "openwrt/package/base-files/files/lib/upgrade/emmc.sh",
                    root / "lib/upgrade/emmc.sh")
    for name in ("init", "write.sh", "factory"):
        shutil.copyfile(HERE / name, root / name)
    (root / "init").chmod(0o755)
    shutil.copyfile(HERE / "layout.sh", root / "lib/g5-layout.sh")
    shutil.copyfile(HERE / "partitions", root / "etc/g5-partitions")
    shutil.copyfile(work / "sysupgrade.tar", root / "sysupgrade.tar")
    with (root / "layout.gpt").open("w") as plan:
        plan.write("label: gpt\n")
        for line in (HERE / "partitions").read_text().splitlines():
            _, start, size, name = line.split()
            plan.write(f'start={start},size={size},name="{name}"\n')
    with (root / "manifest").open("w") as manifest:
        for name in ("layout.gpt", "sysupgrade.tar", "factory", "etc/g5-partitions"):
            print(sha256((root / name).read_bytes()).hexdigest(), " /" + name, file=manifest)
    files = sorted(str(path.relative_to(root)) for path in root.rglob("*"))
    with (work / "installer.cpio").open("wb") as stream:
        subprocess.run(["cpio", "-o", "-H", "newc", "--owner=0:0"], cwd=root,
                       input="\n".join(files) + "\n", text=True, stdout=stream, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        payload(work, args.firmware)
        ramdisk(work, args.inputs)
        fit(work, work / "installer.itb", installer=True)
        shutil.copyfile(work / "installer.itb", args.output)
