"""Check or apply the selected board changes together, including device packages."""

import argparse
from difflib import unified_diff
from pathlib import Path
import subprocess

PATCHES = Path(__file__).resolve().parents[1] / "patches"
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


def apply_modules(root: Path, modules: list[str], check: bool) -> None:
    """Run one atomic git apply. In check mode leave the source tree unchanged."""
    if not modules:
        print("No optional modules selected")
        return
    parts = [(PATCHES / f"{name}.patch").read_text() for name in modules]
    packages = []
    if "led" in modules:
        packages.append("kmod-leds-lp5569")
    if "fan" in modules:
        packages.append("kmod-hwmon-gpiofan")
    if packages:
        parts.append(package_patch(root, packages))
    args = ["git", "apply"]
    if check:
        args.append("--check")
    subprocess.run(args, cwd=root, input="\n".join(parts), text=True, check=True)
    print("Checked" if check else "Applied", *modules)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "apply"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--led", choices=["true", "false"], default="true")
    parser.add_argument("--fan", choices=["true", "false"], default="true")
    parser.add_argument("--thermal", choices=["true", "false"], default="true")
    options = parser.parse_args()
    selected = [name for name in ("led", "fan", "thermal") if getattr(options, name) == "true"]
    apply_modules(options.root, selected, options.action == "check")
