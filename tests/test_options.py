"""Build option regression tests."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.configure import set_default_language, settings
from scripts.modules import required_packages


class OptionsTest(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_build_options(self) -> None:
        """Storage no longer copies upper. Reject untrusted Kconfig values."""
        self.assertIn("CONFIG_LUCI_LANG_ru=y", settings())
        self.assertIn("CONFIG_PACKAGE_luci-i18n-base-ru=y", settings())
        os.environ.update(EXTENDED_STORAGE="true", EXTRA_PACKAGES="htop curl")
        self.assertNotIn("rsync", required_packages(["extended_storage"]))
        self.assertIn("CONFIG_PACKAGE_htop=y", settings())
        os.environ["EXTRA_PACKAGES"] = "curl CONFIG_X=y"
        with self.assertRaises(ValueError):
            settings()

    def test_language(self) -> None:
        """Only change the feed default and fail if the upstream option disappears."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "feeds/luci/modules/luci-base/root/etc/config/luci"
            path.parent.mkdir(parents=True)
            path.write_text("config core main\n\toption lang 'auto'\n")
            set_default_language(root)
            set_default_language(root)
            self.assertEqual(path.read_text(), "config core main\n\toption lang 'en'\n")
            path.write_text("config core main\n")
            with self.assertRaises(ValueError):
                set_default_language(root)

    def test_drivers(self) -> None:
        """Never select both GPIO21 consumers."""
        packages = required_packages(["fan", "pwm"])
        self.assertNotIn("kmod-hwmon-gpiofan", packages)
        self.assertIn("kmod-hwmon-pwmfan", packages)
