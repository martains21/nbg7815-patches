"""Run the patched OpenWrt generator with a simulated board and UCI state."""

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

GENERATOR = Path("package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc")


class WifiWidthTest(unittest.TestCase):
    def setUp(self) -> None:
        """Apply both Wi-Fi patches in their production order."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / GENERATOR
        self.source.parent.mkdir(parents=True)
        shutil.copyfile(Path("openwrt") / GENERATOR, self.source)
        for name in ("open_wifi", "wifi160"):
            patch = Path(f"patches/{name}.patch").resolve()
            subprocess.run(["git", "apply", patch], cwd=self.root, check=True)

    def test_guard(self) -> None:
        """Keep the per-board capability check independent of the setup AP."""
        source = self.source.read_text()
        self.assertIn("index(band.modes || [], 'HE160')", source)
        self.assertIn("width = wide ? 160 : 80;", source)
        self.assertIn("nbg7815-setup-ssid", source)

    @unittest.skipUnless(shutil.which("ucode"), "requires OpenWrt ucode")
    def test_generator(self) -> None:
        """Exercise actual mode selection without accessing a router or changing UCI."""
        source = self.source.read_text().replace("import * as uci from 'uci';", "")
        source = source.replace('uci.cursor().get_all("wireless")', 'json(readfile("config"))')
        source = source.replace("/etc/board.json", "board").replace("/tmp/nbg7815-", "./")
        source = source.replace('/sys/class/ieee80211/${phy_name}/macaddress', 'mac')
        (self.root / "generate.uc").write_text(source)
        (self.root / "mac").write_text("02:00:00:00:00:01")
        (self.root / "config").write_text("{}")
        marker = self.root / "he160"
        for band, path, ready, capable, expected in (
            ("5G", "c000000.wifi+1", True, True, "HE160"),
            ("5G", "c000000.wifi", False, True, "HE80"),
            ("5G", "c000000.wifi", True, False, "HE80"),
            ("5G", "usb1", True, True, "HE80"),
            ("2G", "c000000.wifi", True, True, "HE20"),
        ):
            marker.write_text("ready" if ready else "")
            info = {"he": True, "max_width": 160, "modes": ["HE160"] if capable else ["HE80"]}
            phy = {"path": path, "info": {"bands": {band: info}}}
            board = {"model": {"id": "zyxel,nbg7815"}, "wlan": {"phy0": phy}}
            (self.root / "board").write_text(json.dumps(board))
            output = subprocess.check_output(["ucode", "generate.uc"], cwd=self.root, text=True)
            self.assertIn(f".htmode='{expected}'", output)
            self.assertIn(".disabled='1'", output)
        (self.root / "config").write_text('{"radio0":{".type":"wifi-device","phy":"phy0"}}')
        self.assertEqual(subprocess.check_output(["ucode", "generate.uc"], cwd=self.root), b"")
