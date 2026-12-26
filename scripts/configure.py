"""Generate and validate the optional OpenWrt build settings."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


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
    options = [f"CONFIG_PACKAGE_{package}=y" for package in packages]
    options.extend(["CONFIG_LUCI_LANG_ru=y", "CONFIG_PACKAGE_luci-i18n-base-ru=y"])
    if enabled("EXTENDED_STORAGE"):
        options.extend(["CONFIG_RSYNC_xattr=y", "CONFIG_RSYNC_acl=y"])
    return options


# SHA-256 of both matching NBG7815 factory slots.
STOCK_PSR = (
    ("csr8x11-a12-bt4.2-patch.psr", "7c97d916ea70f61009d717901dadccf7c5af41cd584a9d1e8d03c0336175f985"),
    ("csr8x11-coex.psr", "18cba50f8b80999aca05dae916696a13bed244a8b3acd74bf67ee232e44b22f9"),
)


def install_pskeys(root: Path, source: Path) -> None:
    """Validate both factory files before writing either to a fresh image tree."""
    target = root / "files/etc/bluetooth"
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("PSKEY requires a regular destination directory")
    verified = []
    for name, digest in STOCK_PSR:
        path = source / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"PSKEY requires a regular file at {path}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected NBG7815 PSR checksum for {name}")
        output = target / name
        if output.is_symlink() or output.exists():
            raise ValueError(f"PSKEY destination already exists: {output}")
        verified.append((output, data))
    target.mkdir(parents=True, exist_ok=True)
    for output, data in verified:
        with output.open("xb") as file:
            file.write(data)


def install_translation(root: Path) -> None:
    """Compile the board catalog into the image outside the upgradable LuCI package."""
    view = root / "target/linux/qualcommax/ipq807x/base-files/www/luci-static/resources/view/system/nbg7815.js"
    if not view.is_file():
        return
    target = root / "files/usr/lib/lua/luci/i18n/nbg7815.ru.lmo"
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        tools = Path(temp) / "src"
        shutil.copytree(root / "feeds/luci/modules/luci-base/src", tools)
        subprocess.run(["make", "-C", tools, "po2lmo"], check=True)
        subprocess.run([tools / "po2lmo", "translations/nbg7815.ru.po", target], check=True)
    if not target.is_file() or not target.stat().st_size:
        raise ValueError("Missing compiled Armor G5 Russian translation")


def set_default_language(root: Path) -> None:
    """Set English in the packaged LuCI defaults, leaving restored UCI settings intact."""
    path = root / "feeds/luci/modules/luci-base/root/etc/config/luci"
    config, count = re.subn(
        r"""(?m)^([ \t]*option[ \t]+lang[ \t]+)['"]?(?:auto|en)['"]?[ \t]*$""",
        r"\1'en'", path.read_text()
    )
    if count != 1:
        raise ValueError(f"Expected one LuCI language default in {path}")
    path.write_text(config)


def configure(root: Path) -> None:
    """Append optional settings and install personal files only on local builds."""
    options = settings()
    set_default_language(root)
    install_translation(root)
    if enabled("PERSONAL"):
        if os.getenv("GITHUB_ACTIONS"):
            raise ValueError("PERSONAL is restricted to local builds")
        shutil.copytree("personal/files", root / "files", symlinks=True, dirs_exist_ok=True)
    service = root / "target/linux/qualcommax/ipq807x/base-files/etc/init.d/nbg7815-bluetooth"
    if enabled("BLUETOOTH") and service.is_file():
        install_pskeys(root, Path("vendor/nbg7815"))
    with (root / ".config").open("a") as config:
        for option in options:
            print(option, file=config)


if __name__ == "__main__":
    configure(Path("openwrt"))
