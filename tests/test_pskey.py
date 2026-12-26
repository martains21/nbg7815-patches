"""Exercise Bluetooth key selection without opening a UART or partition."""

import os
from pathlib import Path
from unittest.mock import patch

from scripts.configure import configure, install_pskeys, STOCK_PSR
import subprocess
from tempfile import TemporaryDirectory
import unittest


class PskeyTest(unittest.TestCase):
    def test_local_pair(self) -> None:
        """Only a pair of available PSRs should bypass the inactive-slot lookup."""
        service = Path("modules/bluetooth/etc/init.d/nbg7815-bluetooth").read_text()
        service = service.replace("/etc/bluetooth/", "./")
        script = service + """
unsquashfs() { exit 1; }
find_mtd_index() { touch attempted; }
copy_stock_psr
"""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            patch = root / "csr8x11-a12-bt4.2-patch.psr"
            coex = root / "csr8x11-coex.psr"
            patch.write_text("&1234 = 0000\n")
            for sample, expected in (("&5678 = 0001\n", False), ("", True), ("invalid", True)):
                coex.write_text(sample)
                (root / "attempted").unlink(missing_ok=True)
                subprocess.run(["sh", "-c", script], cwd=root, check=True)
                self.assertEqual((root / "attempted").exists(), expected)

    @patch.dict(os.environ, {"BLUETOOTH": "true", "GITHUB_ACTIONS": "true"}, clear=True)
    def test_repository_pair(self) -> None:
        """Embed exactly the verified pair in CI, excluding baseline and disabled builds."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "files/etc/bluetooth"
            luci = root / "feeds/luci/modules/luci-base/root/etc/config/luci"
            luci.parent.mkdir(parents=True)
            luci.write_text("config core main\n\toption lang auto\n")
            configure(root)
            self.assertFalse(target.exists())
            service = root / "target/linux/qualcommax/ipq807x/base-files/etc/init.d/nbg7815-bluetooth"
            service.parent.mkdir(parents=True)
            service.touch()
            with patch.dict(os.environ, {"BLUETOOTH": "false"}):
                configure(root)
            self.assertFalse(target.exists())
            configure(root)
            self.assertEqual(sorted(target.iterdir()), sorted(target / name for name, _ in STOCK_PSR))
            for name, _ in STOCK_PSR:
                self.assertEqual((target / name).read_bytes(), (Path("vendor/nbg7815") / name).read_bytes())

    def test_incomplete_pair(self) -> None:
        """Reject a missing or altered second file before installing the first."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            first, second = (name for name, _ in STOCK_PSR)
            (root / first).write_bytes((Path("vendor/nbg7815") / first).read_bytes())
            with self.assertRaisesRegex(ValueError, "regular file"):
                install_pskeys(root, root)
            (root / second).write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "checksum"):
                install_pskeys(root, root)
            self.assertFalse((root / "files").exists())
