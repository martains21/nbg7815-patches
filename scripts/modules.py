"""Check or apply the selected board changes together, including device packages."""

import argparse
from difflib import unified_diff
from pathlib import Path
import subprocess

PATCHES = Path(__file__).resolve().parents[1] / "patches"
MODULES = PATCHES.parent / "modules"
BASE_FILES = Path("target/linux/qualcommax/ipq807x/base-files")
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


def module_files(name: str) -> str:
    """Encode new base-files in the same patch transaction as the device profile."""
    directory = MODULES / name
    parts = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        target = BASE_FILES / path.relative_to(directory)
        mode = "100755" if path.stat().st_mode & 0o111 else "100644"
        parts.append(f"diff --git a/{target} b/{target}\nnew file mode {mode}\n")
        parts.extend(unified_diff([], path.read_text().splitlines(True), "/dev/null", f"b/{target}"))
    if not parts:
        raise ValueError(f"No files for module {name}")
    return "".join(parts)


def apply_modules(root: Path, modules: list[str], check: bool) -> None:
    """Run one atomic git apply. In check mode leave the source tree unchanged."""
    if not modules:
        print("No optional modules selected")
        return
    parts = []
    for name in modules:
        if name in ("bluetooth", "wifi160"):
            parts.append(module_files(name))
        else:
            parts.append((PATCHES / f"{name}.patch").read_text())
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
    if "wifi160" in modules:
        packages.extend(["ucode-mod-fs", "ucode-mod-digest"])
    return sorted(set(packages))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "apply"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--led", choices=["true", "false"], default="true")
    parser.add_argument("--fan", choices=["true", "false"], default="true")
    parser.add_argument("--thermal", choices=["true", "false"], default="true")
    parser.add_argument("--bluetooth", choices=["true", "false"], default="true")
    parser.add_argument("--wifi", choices=["160", "80", "stock"], default="160")
    options = parser.parse_args()
    selected = [name for name in ("led", "fan", "thermal", "bluetooth") if getattr(options, name) == "true"]
    if options.wifi == "160":
        selected.append("wifi160")
    apply_modules(options.root, selected, options.action == "check")
