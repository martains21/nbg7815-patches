"""Exercise the actual NBG7815 hook with temporary paths and stubbed hardware."""

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import BASE_FILES, apply_modules

GENERATOR = Path("package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc")
HOOK = BASE_FILES / "lib/preinit/81_nbg7815_wifi"
REGION = BASE_FILES / "etc/board.d/03_nbg7815_country"


class FirstBootTest(unittest.TestCase):
    def setUp(self) -> None:
        """Create a clean Wi-Fi generator and mock sysupgrade configuration."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / GENERATOR).parent.mkdir(parents=True)
        shutil.copyfile(Path("openwrt") / GENERATOR, self.root / GENERATOR)
        (self.root / "etc/config").mkdir(parents=True)
        (self.root / "tmp").mkdir()

    def test_closed(self) -> None:
        """Region alone cannot install the setup hook or enable radios."""
        apply_modules(self.root, ["region"], False)
        self.assertIn("ucidef_set_country 'PA'", (self.root / REGION).read_text())
        self.assertFalse((self.root / HOOK).exists())
        self.assertEqual((self.root / GENERATOR).read_bytes(), (Path("openwrt") / GENERATOR).read_bytes())

    def test_invalid_country(self) -> None:
        """Reject unknown codes before writing files."""
        for code in ("XX", "PA'", "ABC", ""):
            with self.assertRaises(ValueError):
                apply_modules(self.root, ["region"], False, code)
        self.assertFalse((self.root / REGION).exists())

    def test_setup(self) -> None:
        """Only clean first boot may prepare the temporary SSID."""
        apply_modules(self.root, ["region", "open_wifi"], False, "DE")
        self.assertIn("ucidef_set_country 'DE'", (self.root / REGION).read_text())
        hook = (self.root / HOOK).read_text().replace("/etc/", "./etc/").replace("/tmp/", "./tmp/")
        script = """
board_name() { echo zyxel,nbg7815; }
get_mac_label_dt() { echo 02:23:45:67:89:ab; }
boot_hook_add() { "$2"; }
""" + hook
        marker = self.root / "tmp/nbg7815-setup-ssid"
        for saved in ("config/wireless", "config/network", "config/system", "board.json"):
            file = self.root / "etc" / saved
            file.write_text("saved")
            subprocess.run(["bash", "-c", script], cwd=self.root, check=True)
            self.assertFalse(marker.exists())
            file.unlink()
        subprocess.run(["bash", "-c", script], cwd=self.root, check=True)
        self.assertEqual(marker.read_text(), "ArmorG5-89ab")
