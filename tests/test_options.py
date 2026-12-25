"""Build option regression tests."""

import os
import unittest
from unittest.mock import patch

from scripts.configure import settings
from scripts.modules import required_packages


class OptionsTest(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_build_options(self) -> None:
        """Storage requires rsync attributes. Reject untrusted Kconfig values."""
        self.assertEqual(settings(), [])
        os.environ.update(RUSSIAN="true", EXTENDED_STORAGE="true", EXTRA_PACKAGES="htop curl")
        self.assertIn("CONFIG_RSYNC_xattr=y", settings())
        self.assertIn("CONFIG_PACKAGE_luci-i18n-base-ru=y", settings())
        self.assertIn("CONFIG_PACKAGE_htop=y", settings())
        os.environ["EXTRA_PACKAGES"] = "curl CONFIG_X=y"
        with self.assertRaises(ValueError):
            settings()

    def test_drivers(self) -> None:
        """Never select both GPIO21 consumers."""
        packages = required_packages(["fan", "pwm"])
        self.assertNotIn("kmod-hwmon-gpiofan", packages)
        self.assertIn("kmod-hwmon-pwmfan", packages)
