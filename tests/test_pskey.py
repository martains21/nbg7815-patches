"""Exercise Bluetooth key selection without opening a UART or partition."""

import hashlib
import os
from pathlib import Path
from unittest.mock import patch

from scripts.configure import install_pskeys, STOCK_PSR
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

    @patch.dict(os.environ, {"BLUETOOTH": "true"}, clear=True)
    def test_private_embedding(self) -> None:
        """Reject incomplete, altered or public inputs and copy only the verified pair."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            service = root / "target/linux/qualcommax/ipq807x/base-files/etc/init.d/nbg7815-bluetooth"
            service.parent.mkdir(parents=True)
            service.touch()
            target = root / "files/etc/bluetooth"
            data = b"&1234 = 0000\n"
            fixture = tuple((name, hashlib.sha256(data).hexdigest()) for name, _ in STOCK_PSR)
            with patch("scripts.configure.STOCK_PSR", fixture):
                (root / fixture[0][0]).write_bytes(data)
                with self.assertRaisesRegex(ValueError, "regular file"):
                    install_pskeys(root, root)
                second = root / fixture[1][0]
                second.write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError, "checksum"):
                    install_pskeys(root, root)
                second.write_bytes(data)
                for key, value in (("GITHUB_ACTIONS", "true"), ("BLUETOOTH", "false")):
                    with patch.dict(os.environ, {key: value}), self.assertRaises(ValueError):
                        install_pskeys(root, root)
                self.assertFalse(target.exists())
                install_pskeys(root, root)
                self.assertEqual(sorted(target.iterdir()), sorted(target / name for name, _ in fixture))
                with self.assertRaisesRegex(ValueError, "already exists"):
                    install_pskeys(root, root)
