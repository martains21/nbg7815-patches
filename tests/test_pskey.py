"""Exercise Bluetooth key selection without opening a UART or partition."""

from pathlib import Path
import shutil

from scripts.modules import apply_modules, pskey_patch, PROFILE, STOCK_PSR
import subprocess
from tempfile import TemporaryDirectory
import unittest


class PskeyTest(unittest.TestCase):
    def test_local_pair(self) -> None:
        """Load both local files and the generated address without reading eMMC."""
        service = Path("package/nbg7815-bluetooth/files/etc/init.d/nbg7815-bluetooth").read_text()
        self.assertNotIn("unsquashfs", service)
        self.assertNotIn("find_mtd_index", service)
        script = service.replace("/etc/bluetooth/", "./").replace("nbg7815-bt-pskey", "load_key") + """
logger() { :; }
load_key() { echo "$2" >> loaded; }
load_psr
"""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name, _ in STOCK_PSR:
                (root / name).write_text("&1234 = 0000\n")
            subprocess.run(["sh", "-c", script], cwd=root, check=True)
            self.assertEqual((root / "loaded").read_text().splitlines(),
                             ["./" + name for name, _ in STOCK_PSR] + ["/tmp/nbg7815-mac.psr"])

    def test_repository_pair(self) -> None:
        """A single apply installs the package and verified files only for Bluetooth."""
        with TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "package/nbg7815-bluetooth-firmware/files"
            (root / PROFILE).parent.mkdir(parents=True)
            shutil.copyfile(Path("openwrt") / PROFILE, root / PROFILE)
            apply_modules(root, [], False)
            self.assertFalse(target.exists())
            apply_modules(root, ["bluetooth"], True)
            self.assertFalse(target.exists())
            for _ in range(2):
                apply_modules(root, ["bluetooth"], False)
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
                pskey_patch(root)
            (root / second).write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "checksum"):
                pskey_patch(root)
