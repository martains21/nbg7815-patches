"""Exercise Bluetooth key selection without opening a UART or partition."""

from pathlib import Path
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
