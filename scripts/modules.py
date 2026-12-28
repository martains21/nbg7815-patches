"""Check or apply the selected board changes together, including device packages."""

import argparse
import hashlib
import os
from difflib import unified_diff
from pathlib import Path
import subprocess

PATCHES = Path(__file__).resolve().parents[1] / "patches"
MODULES = PATCHES.parent / "modules"
BASE_FILES = Path("target/linux/qualcommax/ipq807x/base-files")
SWITCHES = ("led", "fan", "thermal", "bluetooth", "diagnostics", "luci")
OPT_IN = ("open_wifi", "extended_storage", "pwm", "softflow")
DEFAULT_ON = ("cpufreq", "ethernet_diag", "idle800", "ath212")
PROFILES = ("balanced", "silent", "performance")
PROFILE = "target/linux/qualcommax/image/ipq807x.mk"


# SHA-256 of both matching NBG7815 factory slots.
STOCK_PSR = (
    ("csr8x11-a12-bt4.2-patch.psr", "7c97d916ea70f61009d717901dadccf7c5af41cd584a9d1e8d03c0336175f985"),
    ("csr8x11-coex.psr", "18cba50f8b80999aca05dae916696a13bed244a8b3acd74bf67ee232e44b22f9"),
)


def pskey_patch(source: Path) -> str:
    """Stage both exact factory files in the local firmware package or reject the pair."""
    parts = []
    for name, digest in STOCK_PSR:
        path = source / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"PSKEY requires a regular file at {path}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected NBG7815 PSR checksum for {name}")
        target = f"package/nbg7815-bluetooth-firmware/files/{name}"
        parts.extend(unified_diff([], data.decode("ascii").splitlines(True), "/dev/null", "b/" + target))
    return "".join(parts)


def package_patch(root: Path, packages: list[str]) -> str:
    """Extend only the NBG7815 profile. Reject an unknown or duplicate profile."""
    original = (root / PROFILE).read_text()
    marker = "\nendef\nTARGET_DEVICES += zyxel_nbg7815\n"
    if original.count(marker) != 1:
        raise ValueError(f"{PROFILE}: expected one NBG7815 profile")
    profile = original.split(marker)[0].rsplit("define Device/", 1)[-1]
    if not profile.startswith("zyxel_nbg7815\n"):
        raise ValueError(f"{PROFILE}: unexpected NBG7815 profile")
    packages = [name for name in packages if name not in profile.split()]
    if not packages:
        return ""
    updated = original.replace(marker, "\n\tDEVICE_PACKAGES += " + " ".join(packages) + marker)
    return "".join(unified_diff(original.splitlines(True), updated.splitlines(True),
                                "a/" + PROFILE, "b/" + PROFILE))


def module_files(name: str, *, country: str = "PA", controls: str = "", features: tuple[str, ...] = ()) -> str:
    """Encode new base-files in the same patch transaction as the device profile."""
    directory = MODULES / name
    destination = BASE_FILES
    if (MODULES.parent / "package" / name).is_dir():
        destination = Path("package") / name
        directory = MODULES.parent / destination
    elif name == "storage-fstools":
        destination = Path("package/system/fstools/patches")
    parts = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        target = destination / path.relative_to(directory)
        mode = "100755" if path.stat().st_mode & 0o111 else "100644"
        parts.append(f"diff --git a/{target} b/{target}\nnew file mode {mode}\n")
        content = path.read_text()
        if name == "luci" and path.name == "features":
            content = " ".join(features) + "\n"
        if name == "region":
            content = content.replace("@COUNTRY@", country)
        if name == "controls" and path.name == "nbg7815" and path.parent.name == "config":
            content = controls
        parts.extend(unified_diff([], content.splitlines(True), "/dev/null", f"b/{target}"))
    if not parts:
        raise ValueError(f"No files for module {name}")
    return "".join(parts)


def control_files(modules: list[str], profile: str) -> str:
    """Install only the selected UCI sections, with optional LuCI integration."""
    if profile not in PROFILES:
        raise ValueError(f"FAN_PROFILE must be one of {PROFILES}")
    source = MODULES / "controls/etc/config/nbg7815"
    fan, bar = source.read_text().split("\n\n")
    sections = []
    if "fan" in modules:
        sections.append(fan.replace("@PROFILE@", profile))
    if "led" in modules:
        sections.append(bar.strip())
    if "cpufreq" in modules:
        sections.append("config cpufreq 'cpu'\n\toption governor 'schedutil'")
    if "bluetooth" in modules and "luci" in modules:
        sections.append("config bluetooth 'bluetooth'")
    if not sections:
        return ""
    patch = module_files("controls", controls="\n\n".join(sections) + "\n")
    if "luci" in modules:
        patch += module_files("luci", features=tuple(modules))
    return patch


def apply_modules(root: Path, modules: list[str], check: bool, country: str = "PA",
                  profile: str = "balanced") -> None:
    """Run one atomic git apply. In check mode leave the source tree unchanged."""
    if country not in Path(__file__).with_name("countries.txt").read_text().split():
        raise ValueError("COUNTRY must be a wireless-regdb country code or 00")
    if not modules:
        print("No optional modules selected")
        return
    if "pwm" in modules and "fan" not in modules:
        raise ValueError("PWM=true requires FAN=true")
    modes = set(modules).intersection(("steering", "steering_off", "adaptive"))
    if len(modes) > 1:
        raise ValueError("ADAPTIVE=true requires STEERING=stock")
    parts = []
    if modes.intersection(("steering", "steering_off")) or "softflow" in modules:
        parts.append(module_files("netseed"))
    if "bluetooth" in modules and "luci" in modules:
        parts.append(module_files("nbg7815-pair"))
    controls = control_files(modules, profile)
    if controls:
        parts.append(controls)
    for name in modules:
        if name == "bluetooth":
            parts.append(module_files("nbg7815-bluetooth"))
            parts.append(module_files("nbg7815-bluetooth-firmware"))
            parts.append(pskey_patch(MODULES.parent / "vendor/nbg7815"))
            continue
        if name == "ath212":
            parts.append(module_files("ath11k-firmware-ipq8074-g5"))
            continue
        if name == "idle800":
            parts.append((PATCHES / f"{name}.patch").read_text())
            continue
        if name == "steering_off":
            parts.append(module_files("steering").replace("packet_steering=2", "packet_steering=0"))
            continue
        if name in ("luci", "ethernet_diag"):
            continue
        if name in ("led", "fan", "thermal", "open_wifi", "wifi160"):
            patch = "pwm" if name == "fan" and "pwm" in modules else name
            parts.append((PATCHES / f"{patch}.patch").read_text())
        if name == "fan":
            if "pwm" in modules:
                parts.append((PATCHES / "cooling.patch").read_text())
            else:
                parts.append(module_files("fanctld"))
        if name == "extended_storage":
            parts.append((PATCHES / "storage-rootdisk.patch").read_text())
            parts.append(module_files("storage-fstools"))
            parts.append((PATCHES / "storage-restore.patch").read_text())
            name = "storage"
        if name not in ("fan", "thermal", "pwm"):
            parts.append(module_files(name, country=country))
    packages = required_packages(modules)
    if packages:
        parts.append(package_patch(root, packages))
    pending = [part for part in parts if part]
    args = ["git", "apply"]
    if "bluetooth" in modules:
        # Preserve whitespace in the hash-verified factory files.
        args.append("--whitespace=nowarn")
    if pending and subprocess.run(args + ["--check"], cwd=root, input="\n".join(pending),
                                  text=True, capture_output=True).returncode:
        # Only skip complete patches whose reverse matches this source tree.
        pending = [part for part in pending if subprocess.run(
            args + ["--check", "--reverse"], cwd=root, input=part,
            text=True, capture_output=True).returncode]
        print(f"Already present: {len(parts) - len(pending)} patch groups")
    if pending:
        if check:
            args.append("--check")
        subprocess.run(args, cwd=root, input="\n".join(pending), text=True, check=True)
    print("Checked" if check else "Applied", *modules)


def required_packages(modules: list[str]) -> list[str]:
    """Return unique OpenWrt dependencies for the selected board modules."""
    packages = []
    if "ath212" in modules:
        packages.extend(["-ath11k-firmware-ipq8074", "ath11k-firmware-ipq8074-g5"])
    if "ethernet_diag" in modules:
        packages.append("ethtool-full")
    if "adaptive" in modules:
        packages.append("ucode-mod-fs")
    if "led" in modules:
        packages.append("kmod-leds-lp5569")
    if "extended_storage" in modules:
        packages.extend(["kmod-fs-ext4", "block-mount", "blkid", "lsblk", "losetup", "e2fsprogs",
                         "sfdisk", "tune2fs", "resize2fs"])
    if "pwm" in modules:
        packages.extend(["kmod-gpio-pwm", "kmod-hwmon-pwmfan"])
    if "bluetooth" in modules:
        if "luci" in modules:
            packages.append("nbg7815-pair")
        packages.append("nbg7815-bluetooth")
    if "wifi160" in modules or "diagnostics" in modules:
        packages.extend(["ucode-mod-fs", "ucode-mod-digest"])
    return sorted(set(packages))


def steering_module(mode: str, adaptive: str | None) -> str | None:
    """Select one backend. Keep explicit all/disabled and legacy stock commands."""
    if adaptive not in (None, "true", "false"):
        raise ValueError("ADAPTIVE must be true or false")
    if mode in ("all", "true"):
        return "steering"
    if mode == "disabled":
        return "steering_off"
    if mode not in ("auto", "stock", "false"):
        raise ValueError("STEERING must be auto, stock, all or disabled")
    if adaptive == "true" or (mode == "auto" and adaptive is None):
        return "adaptive"
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "apply"])
    parser.add_argument("root", type=Path)
    for name in (*SWITCHES, *OPT_IN, *DEFAULT_ON):
        variable = "LUCI_CONTROLS" if name == "luci" else name.upper()
        default = "false" if name in OPT_IN else "true"
        parser.add_argument("--" + name.replace("_", "-"), choices=["true", "false"],
                            default=os.getenv(variable, default))
    parser.add_argument("--wifi", choices=["160", "80", "stock"], default=os.getenv("WIFI", "160"))
    parser.add_argument("--steering", default=os.getenv("STEERING", "auto"))
    parser.add_argument("--adaptive", default=os.getenv("ADAPTIVE"))
    parser.add_argument("--country", default=os.getenv("COUNTRY", "PA"))
    parser.add_argument("--fan-profile", choices=PROFILES, default=os.getenv("FAN_PROFILE", "balanced"))
    options = parser.parse_args()
    # argparse does not validate choices supplied by environment defaults.
    if options.wifi not in ("160", "80", "stock"):
        parser.error("WIFI must be 160, 80 or stock")
    selected = []
    for name in (*SWITCHES, *OPT_IN, *DEFAULT_ON):
        value = getattr(options, name)
        if value not in ("true", "false"):
            parser.error(f"{name.upper()} must be true or false")
        if value == "true":
            selected.append(name)
    try:
        mode = steering_module(options.steering, options.adaptive)
    except ValueError as error:
        parser.error(str(error))
    if mode:
        selected.append(mode)
    if options.wifi == "160":
        selected.append("wifi160")
    selected.append("region")
    try:
        apply_modules(options.root, selected, options.action == "check", options.country.upper(), options.fan_profile)
        if options.action == "apply" and os.getenv("G5_REPORT"):
            report = Path(os.environ["G5_REPORT"])
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(f"Modules checked and applied or present: {' '.join(selected)}\n"
                              f"Country: {options.country.upper()}\nWiFi: {options.wifi}\n"
                              f"Fan profile: {options.fan_profile}\n"
                              f"Direct Extroot: {'enabled' if 'extended_storage' in selected else 'disabled'}\n"
                              f"Dependencies: {' '.join(required_packages(selected))}\n")
    except ValueError as error:
        parser.error(str(error))
