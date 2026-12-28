"""Check the layout B overlay against the pinned OpenWrt sources."""

import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from installer.profile_b import prepare
from scripts.modules import BASE_FILES, PROFILE


class ProfileTest(unittest.TestCase):
    def test_project_profile(self) -> None:
        """Combine project defaults with B without replacing the other board profiles."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("target/linux/qualcommax", "package/network/config/wifi-scripts",
                         "package/kernel/linux/modules", "package/base-files/files", "package/system/fstools"):
                shutil.copytree(Path("openwrt") / name, root / name, symlinks=True)
            subprocess.run(["python3", "scripts/modules.py", "apply", root], check=True,
                           env={"PATH": os.environ["PATH"]})
            prepare(root)
            base = root / BASE_FILES
            self.assertIn("EMMC_DATA_DEV=/dev/mmcblk0p10", (base / "lib/upgrade/platform.sh").read_text())
            self.assertIn("ucidef_set_compat_version 2.0", (base / "etc/board.d/02_network").read_text())
            self.assertEqual((base / "etc/g5-partitions").read_bytes(),
                             Path("installer/b/partitions").read_bytes())
            self.assertFalse((base / "usr/sbin/nbg7815-extroot").exists())
            profile = (root / PROFILE).read_text().split("define Device/zyxel_nbg7815")[1].split("endef")[0]
            self.assertIn("DEVICE_COMPAT_VERSION := 2.0", profile)
            self.assertIn("nbg7815-bluetooth", profile)
            self.assertIn("ath11k-firmware-ipq8074-g5", profile)
