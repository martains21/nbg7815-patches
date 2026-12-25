"""Check or apply the selected board changes together, including device packages."""

import argparse
import os
from difflib import unified_diff
from pathlib import Path
import subprocess

PATCHES = Path(__file__).resolve().parents[1] / "patches"
MODULES = PATCHES.parent / "modules"
BASE_FILES = Path("target/linux/qualcommax/ipq807x/base-files")
SWITCHES = ("led", "fan", "thermal", "bluetooth", "diagnostics")
PROFILE = "target/linux/qualcommax/image/ipq807x.mk"


def package_patch(root: Path, packages: list[str]) -> str:
    """Extend only the NBG7815 profile. Reject an unknown or duplicate profile."""
    original = (root / PROFILE).read_text()
    marker = "\nendef\nTARGET_DEVICES += zyxel_nbg7815\n"
    if original.count(marker) != 1:
        raise ValueError(f"{PROFILE}: expected one NBG7815 profile")
    updated = original.replace(marker, "\n\tDEVICE_PACKAGES += " + " ".join(packages) + marker)
    return "".join(unified_diff(original.splitlines(True), updated.splitlines(True),
                                "a/" + PROFILE, "b/" + PROFILE))


def module_files(name: str, country: str) -> str:
    """Encode new base-files in the same patch transaction as the device profile."""
    directory = MODULES / name
    parts = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        target = BASE_FILES / path.relative_to(directory)
        mode = "100755" if path.stat().st_mode & 0o111 else "100644"
        parts.append(f"diff --git a/{target} b/{target}\nnew file mode {mode}\n")
        content = path.read_text()
        if name == "region":
            content = content.replace("@COUNTRY@", country)
        parts.extend(unified_diff([], content.splitlines(True), "/dev/null", f"b/{target}"))
    if not parts:
        raise ValueError(f"No files for module {name}")
    return "".join(parts)


def apply_modules(root: Path, modules: list[str], check: bool, country: str = "PA") -> None:
    """Run one atomic git apply. In check mode leave the source tree unchanged."""
    if country not in Path(__file__).with_name("countries.txt").read_text().split():
        raise ValueError("COUNTRY must be a wireless-regdb country code or 00")
    if not modules:
        print("No optional modules selected")
        return
    parts = []
    for name in modules:
        if name in ("led", "fan", "thermal", "open_wifi"):
            parts.append((PATCHES / f"{name}.patch").read_text())
        if name not in ("led", "fan", "thermal"):
            parts.append(module_files(name, country))
    packages = required_packages(modules)
    if packages:
        parts.append(package_patch(root, packages))
    args = ["git", "apply"]
    if check:
        args.append("--check")
    subprocess.run(args, cwd=root, input="\n".join(parts), text=True, check=True)
    print("Checked" if check else "Applied", *modules)


def required_packages(modules: list[str]) -> list[str]:
    """Return unique OpenWrt dependencies for the selected board modules."""
    packages = []
    if "led" in modules:
        packages.append("kmod-leds-lp5569")
    if "fan" in modules:
        packages.append("kmod-hwmon-gpiofan")
    if "bluetooth" in modules:
        packages.extend(["bluez-utils", "squashfs-tools-unsquashfs", "ucode-mod-fs"])
    if "wifi160" in modules or "diagnostics" in modules:
        packages.extend(["ucode-mod-fs", "ucode-mod-digest"])
    return sorted(set(packages))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "apply"])
    parser.add_argument("root", type=Path)
    for name in SWITCHES:
        parser.add_argument(f"--{name}", choices=["true", "false"], default="true")
    parser.add_argument("--wifi", choices=["160", "80", "stock"], default="160")
    parser.add_argument("--open-wifi", choices=["true", "false"], default=os.getenv("OPEN_WIFI", "false"))
    parser.add_argument("--country", default=os.getenv("COUNTRY", "PA"))
    options = parser.parse_args()
    if options.open_wifi not in ("true", "false"):
        parser.error("OPEN_WIFI must be true or false")
    selected = [name for name in SWITCHES if getattr(options, name) == "true"]
    if options.wifi == "160":
        selected.append("wifi160")
    selected.append("region")
    if options.open_wifi == "true":
        selected.append("open_wifi")
    try:
        apply_modules(options.root, selected, options.action == "check", options.country.upper())
    except ValueError as error:
        parser.error(str(error))
