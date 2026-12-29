"""Build option regression tests."""

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.configure import configure, settings
from scripts.modules import required_packages


class OptionsTest(unittest.TestCase):
    def test_linux_version(self) -> None:
        """Exercise recursive make without a checkout or a kernel build."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Makefile").write_text(Path("Makefile").read_text() + """
probe:
	$(MAKE) -f linux.mk
""")
            (root / "linux.mk").write_text("""VERSION = 6
all:
	@test "$(VERSION)" = 6
	@test "$$EXTRA_PACKAGES" = "lsblk sfdisk"
""")
            subprocess.run(["make", "probe", "VERSION=25.12.7", "EXTRA_PACKAGES=lsblk sfdisk"],
                           cwd=root, check=True)

    @patch.dict(os.environ, {}, clear=True)
    def test_build_options(self) -> None:
        """Storage no longer copies upper. Reject untrusted Kconfig values."""
        self.assertEqual(settings(), [])
        os.environ.update(EXTENDED_STORAGE="true", EXTRA_PACKAGES="htop curl")
        self.assertNotIn("rsync", required_packages(["extended_storage"]))
        self.assertIn("CONFIG_PACKAGE_htop=y", settings())
        os.environ["EXTRA_PACKAGES"] = "curl CONFIG_X=y"
        with self.assertRaises(ValueError):
            settings()

    @patch.dict(os.environ, {}, clear=True)
    def test_language(self) -> None:
        """Keep upstream LuCI untouched and omit language packs on a fresh build."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "feeds/luci/modules/luci-base/root/etc/config/luci"
            path.parent.mkdir(parents=True)
            original = "config core main\n\toption lang 'auto'\n"
            path.write_text(original)
            configure(root)
            self.assertEqual(path.read_text(), original)
            self.assertEqual((root / ".config").read_text(), "")

    def test_drivers(self) -> None:
        """Never select both GPIO21 consumers."""
        packages = required_packages(["fan", "pwm"])
        self.assertNotIn("kmod-hwmon-gpiofan", packages)
        self.assertIn("kmod-hwmon-pwmfan", packages)
