"""Generate and validate the optional OpenWrt build settings."""

import os
from pathlib import Path
import re
import shutil


def enabled(name: str) -> bool:
    """Read an explicit boolean build option or reject an invalid value."""
    value = os.getenv(name, "false")
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false")
    return value == "true"


def settings() -> list[str]:
    """Return requested Kconfig assignments without interpreting package names as code."""
    packages = os.getenv("EXTRA_PACKAGES", "").split()
    for package in packages:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", package):
            raise ValueError(f"Invalid EXTRA_PACKAGES name: {package!r}")
    return [f"CONFIG_PACKAGE_{package}=y" for package in packages]


def configure(root: Path) -> None:
    """Append optional settings and install personal files only on local builds."""
    options = settings()
    if enabled("PERSONAL"):
        if os.getenv("GITHUB_ACTIONS"):
            raise ValueError("PERSONAL is restricted to local builds")
        shutil.copytree("personal/files", root / "files", symlinks=True, dirs_exist_ok=True)
    with (root / ".config").open("a") as config:
        for option in options:
            print(option, file=config)


if __name__ == "__main__":
    configure(Path("openwrt"))
