"""Fail before compiling if OpenWrt silently dropped a requested driver or utility."""

from pathlib import Path

from modules import PROFILE
from configure import settings


def check_config(root: Path) -> None:
    """Check the selected device packages in a defconfig-expanded source tree."""
    profile = (root / PROFILE).read_text().split("define Device/zyxel_nbg7815\n")[1].split("endef")[0]
    packages = []
    for line in profile.replace("\\\n", " ").splitlines():
        if line.strip().startswith("DEVICE_PACKAGES"):
            packages.extend(line.split("=", 1)[1].split())
    if not packages:
        raise SystemExit("NBG7815 has no device packages")
    config = set((root / ".config").read_text().splitlines())
    missing = []
    for package in packages:
        name = package.removeprefix("-")
        included = f"CONFIG_PACKAGE_{name}=y" in config
        if included == package.startswith("-"):
            missing.append(package)
    missing.extend(option for option in settings() if option not in config)
    if missing:
        raise SystemExit("Unmet device package selections: " + ", ".join(missing))
    print("Device packages:", *packages)


if __name__ == "__main__":
    check_config(Path("openwrt"))
