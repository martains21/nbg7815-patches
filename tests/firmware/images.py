"""Audit unpacked NBG7815 Actions artifacts without executing their contents."""

import argparse
import hashlib
import re
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory

MIB = 1024 * 1024
FIT = bytes.fromhex("d00dfeed")


def verify_hashes(directory: Path) -> None:
    """Require an exact, duplicate-free checksum list of the flat artifact."""
    files = set(directory.iterdir())
    sums = directory / "sha256sums"
    if sums not in files or any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError(f"{directory}: expected regular files and sha256sums")
    files.remove(sums)
    for line in sums.read_text().splitlines():
        digest, name = line.split("  ", 1)
        file = directory / name
        if file not in files or file.name != name:
            raise ValueError(f"Unknown or duplicate file: {name}")
        with file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Invalid digest: {name}")
        files.remove(file)
    if files:
        raise ValueError(f"Missing checksums: {files}")


def check_size(kernel: int, root: int) -> None:
    """Require a FIT that fits HLOS and room after SquashFS for a writable layer."""
    if not 0 < kernel <= 6 * MIB:
        raise ValueError(f"Kernel size {kernel} outside the 6 MiB slot")
    if not 0 < root < 60 * MIB or root % 65536:
        raise ValueError(f"Invalid root size {root} for the 60 MiB slot and 64 KiB alignment")


def image_paths(squashfs: Path) -> set[str]:
    """List SquashFS paths and reject board commands without owner execute permission."""
    listing = subprocess.check_output(["unsquashfs", "-lln", squashfs], text=True)
    paths = set()
    for line in listing.splitlines():
        metadata, separator, entry = line.partition(" squashfs-root/")
        if not separator:
            continue
        path = entry.split(" -> ", 1)[0] if metadata.startswith("l") else entry
        paths.add(path)
        if path.startswith(("etc/init.d/nbg7815", "usr/bin/nbg7815", "usr/sbin/nbg7815",
                            "usr/libexec/nbg7815", "usr/libexec/rpcd/nbg7815.",
                            "usr/libexec/platform/nbg7815", "etc/init.d/fanctld",
                            "bin/fanctl", "sbin/fanctld", "lib/nbg7815-direct")):
            if not metadata.startswith("-") or metadata[3] != "x":
                raise ValueError(f"Expected executable board command: {path}")
    if not paths:
        raise ValueError("Empty or unrecognized SquashFS listing")
    return paths


def check_files(paths: set[str], modules: set[str], merge: bool, legacy_gpio: bool = False,
                manual_bt: bool = True, bluez: bool = False) -> None:
    """Match the selected modules and startup links to the actual SquashFS listing."""
    def expect(path: str, enabled: bool) -> None:
        """Reject missing features and unexpected opt-in features."""
        if (path in paths) != enabled:
            raise ValueError(f"{path}: expected present={enabled}")

    def service(name: str, priority: str, enabled: bool) -> None:
        """Require both the init script and its boot entry."""
        expect(f"etc/init.d/{name}", enabled)
        expect(f"etc/rc.d/S{priority}{name}", enabled)

    controls = bool(modules.intersection(("led", "fan", "cpufreq")))
    controls |= bluez and "luci" in modules
    if bluez:
        for path in ("usr/bin/bluetoothctl", "usr/bin/bluetoothd", "usr/bin/hciattach",
                     "usr/bin/nbg7815-bt-pskey", "usr/libexec/nbg7815-bt"):
            expect(path, True)
    storage = "extended_storage" in modules
    daemon = "fan" in modules and "pwm" not in modules and not legacy_gpio
    service("fanctld", "95", daemon)
    expect("sbin/fanctld", daemon)
    expect("bin/fanctl", daemon)
    expect("etc/config/fanctld", daemon)
    service("nbg7815", "98", controls)
    legacy_storage = storage and "etc/init.d/nbg7815-storage" in paths
    service("nbg7815-storage", "12", legacy_storage)
    service("nbg7815-finalize", "99", storage)
    if storage:
        service("done", "95", True)
    expect("usr/bin/nbg7815-wifi-layout", "wifi160" in modules)
    service("nbg7815-wifi", "09", "wifi160" in modules)
    expect("etc/init.d/nbg7815-bluetooth", "bluetooth" in modules)
    if not manual_bt:
        expect("etc/rc.d/S96nbg7815-bluetooth", "bluetooth" in modules)
    if manual_bt and any(re.fullmatch(r"etc/rc.d/S[0-9]+nbg7815-bluetooth", path) for path in paths):
        raise ValueError("Unexpected Bluetooth autostart")
    expect("etc/config/nbg7815", controls)
    expect("usr/libexec/nbg7815-panel", "led" in modules)
    expect("usr/bin/nbg7815-diag", "diagnostics" in modules)
    expect("lib/preinit/81_nbg7815_wifi", "open_wifi" in modules)
    expect("lib/nbg7815-cpu.sh", "cpufreq" in modules)
    seeded = bool(modules.intersection(("steering", "steering_off")))
    expect("etc/uci-defaults/98_nbg7815_steering", seeded)
    expect("etc/uci-defaults/98_nbg7815_softflow", "softflow" in modules)
    if "softflow" in modules or "steering_off" in modules:
        expect("lib/preinit/82_nbg7815_steering", True)
    service("nbg7815-adaptive", "94", "adaptive" in modules)
    expect("usr/libexec/platform/nbg7815-adaptive.uc", "adaptive" in modules)
    if "adaptive" in modules:
        expect("usr/libexec/platform/packet-steering.sh", True)
    if "ethernet_diag" in modules:
        expect("usr/sbin/ethtool", True)
    page = controls and "luci" in modules
    expect("www/luci-static/resources/view/system/nbg7815.js", page)
    expect("usr/share/luci/menu.d/nbg7815.json", page)
    expect("usr/share/rpcd/acl.d/nbg7815.json", page)
    expect("usr/libexec/nbg7815-cooling", page)
    expect("usr/sbin/nbg7815-extroot", storage)
    expect("etc/uci-defaults/99_nbg7815_storage", legacy_storage)
    expect("lib/nbg7815-merge.sh", storage and merge)
    if storage:
        tools = ["blkid", "block", "e2fsck"]
        if merge:
            tools.extend(["sfdisk", "resize2fs", "tune2fs"])
        for tool in tools:
            if not any(f"{prefix}/{tool}" in paths for prefix in ("bin", "sbin", "usr/bin", "usr/sbin")):
                raise ValueError(f"Missing executable: {tool}")


def verify(directory: Path, revision: str) -> None:
    """Check board identity, sizes, variant and installed files. Never unpack tar paths."""
    verify_hashes(directory)
    report = (directory / "modules.txt").read_text().splitlines()
    if revision and report[report.index(". revision") + 1] != revision:
        raise ValueError("Artifact source revision does not match workflow")
    modules = set(report[0].split(": ", 1)[1].split())
    dependencies = next(line for line in report if line.startswith("Dependencies:")).split()
    if "-standard-" in directory.name and "extended_storage" in modules:
        raise ValueError("Storage enabled in standard artifact")
    if "-auto-extroot-" in directory.name and "extended_storage" not in modules:
        raise ValueError("Storage missing from auto-extroot artifact")
    if "-wifi-off" in directory.name and "open_wifi" in modules:
        raise ValueError("Open Wi-Fi enabled in Wi-Fi off artifact")
    image, = directory.glob("*zyxel_nbg7815-squashfs-sysupgrade.bin")
    initramfs, = directory.glob("*zyxel_nbg7815-initramfs-uImage.itb")
    factory, = directory.glob("*zyxel_nbg7815-squashfs-factory.bin")
    with initramfs.open("rb") as boot, factory.open("rb") as fs:
        if boot.read(4) != FIT or fs.read(4) != b"hsqs":
            raise ValueError("Invalid initramfs FIT or factory SquashFS")
    with tarfile.open(image, "r:") as archive, TemporaryDirectory() as temp:
        control, = [m for m in archive if m.name.endswith("/CONTROL") and m.isfile()]
        prefix = control.name.removesuffix("/CONTROL")
        if prefix not in ("sysupgrade-zyxel_nbg7815", "sysupgrade-zyxel,nbg7815"):
            raise ValueError(f"Unexpected board: {prefix}")
        kernel, = [m for m in archive if m.name == prefix + "/kernel" and m.isfile()]
        root, = [m for m in archive if m.name == prefix + "/root" and m.isfile()]
        check_size(kernel.size, root.size)
        if archive.extractfile(kernel).read(4) != FIT:
            raise ValueError("Missing kernel FIT")
        squashfs = Path(temp) / "root"
        squashfs.write_bytes(archive.extractfile(root).read())
        paths = image_paths(squashfs)
        check_files(paths, modules, "sfdisk" in dependencies, "kmod-hwmon-gpiofan" in dependencies,
                    manual_bt="Bluetooth startup: manual" in report, bluez="nbg7815-bluetooth" in dependencies or "bluez-daemon" in dependencies)
        if "extended_storage" in modules and "rsync" not in dependencies:
            if "etc/init.d/nbg7815-storage" in paths or "Direct Extroot: enabled" not in report:
                raise ValueError("Unexpected storage startup mode")
        if "Direct Extroot: enabled" in report:
            for path in ("lib/nbg7815-direct", "lib/preinit/79_nbg7815_guard", "lib/preinit/81_nbg7815_confirm"):
                if path not in paths:
                    raise ValueError(f"Missing direct Extroot helper: {path}")
            library = subprocess.check_output(["unsquashfs", "-cat", squashfs, "lib/libfstools.so"])
            if "rsync" not in dependencies and b"G5_LOOP" not in library:
                raise ValueError("Missing pre-format GPT hook")
            if b"/lib/nbg7815-direct" not in library or b"G5_INSTALL" not in library:
                raise ValueError("Missing direct Extroot patch in libfstools")
        if "nbg7815-pair" in dependencies and "usr/libexec/rpcd/nbg7815.pair" not in paths:
            raise ValueError("Missing BlueZ pairing agent")
        if "usr/share/luci/menu.d/nbg7815.json" in paths:
            features = subprocess.check_output(["unsquashfs", "-cat", squashfs,
                                                 "usr/share/nbg7815/features"], text=True)
            if set(features.split()) != set(modules):
                raise ValueError("LuCI build features differ from the build report")
        if "ath212" in modules:
            version = subprocess.check_output(["unsquashfs", "-cat", squashfs,
                                               "lib/firmware/IPQ8074/fw_version.txt"])
            if not version.startswith(b"WLAN.HK.2.12-01460-"):
                raise ValueError("Unexpected IPQ8074 firmware revision")
        if "PSKEY policy: bundled with bluetooth" in report:
            for name in ("csr8x11-a12-bt4.2-patch.psr", "csr8x11-coex.psr"):
                path = "etc/bluetooth/" + name
                if (path in paths) != ("bluetooth" in modules):
                    raise ValueError(f"Unexpected Bluetooth payload configuration: {path}")
                if path in paths:
                    installed = subprocess.check_output(["unsquashfs", "-cat", squashfs, path])
                    source = Path(__file__).resolve().parents[2] / "vendor/nbg7815" / name
                    if installed != source.read_bytes():
                        raise ValueError(f"Modified Bluetooth firmware: {name}")
        print(f"{directory.name} OK | kernel {kernel.size} bytes | root {root.size} bytes | "
              f"remaining {(60 * MIB - root.size) / MIB:.2f} MiB in rootfs slot")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--revision", default="")
    parser.add_argument("--pair", action="store_true")
    args = parser.parse_args()
    directories = [p.parent for p in args.directory.rglob("sha256sums")]
    if not directories:
        raise SystemExit("No firmware artifacts found")
    # Earlier single-image runs predate the storage matrix.
    paired_build = any("-standard-" in p.name or "-auto-extroot-" in p.name for p in directories)
    if args.pair and paired_build and (len(directories) != 2 or not all(
        any(name in p.name for p in directories) for name in ("-standard-", "-auto-extroot-")
    )):
        raise SystemExit("Expected both standard and auto-extroot artifacts")
    for directory in directories:
        verify(directory, args.revision)
