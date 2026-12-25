"""Integration tests against a pristine checkout in openwrt/."""

from itertools import combinations
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import BASE_FILES, PROFILE, SWITCHES, apply_modules

DTS = "target/linux/qualcommax/files/arch/arm64/boot/dts/qcom/ipq8074-nbg7815.dts"
LEDS = "package/kernel/linux/modules/leds.mk"


class ModulesTest(unittest.TestCase):
    def setUp(self) -> None:
        """Copy only the files touched by the backports."""
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        for name in (PROFILE, DTS, LEDS):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path("openwrt") / name, dest)

    def test_combinations(self) -> None:
        """Every selection must work without changing unrelated devices."""
        modules_available = (*SWITCHES, "wifi160")
        for size in range(len(modules_available) + 1):
            for modules in combinations(modules_available, size):
                with self.subTest(modules=modules):
                    root = self.root / str(modules)
                    for name in (PROFILE, DTS, LEDS):
                        (root / name).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(self.root / name, root / name)
                    apply_modules(root, list(modules), True)
                    self.assertEqual((root / DTS).read_bytes(), (self.root / DTS).read_bytes())
                    apply_modules(root, list(modules), False)
                    dts = (root / DTS).read_text()
                    profile = (root / PROFILE).read_text().split("define Device/zyxel_nbg7815\n")[1].split("endef")[0]
                    self.assertEqual(dts.count('compatible = "ti,lp5569"'), 3 if "led" in modules else 0)
                    self.assertEqual(dts.count('compatible = "ti,tmp103"'), 2 if "thermal" in modules else 1)
                    self.assertEqual("cluster_fan:" in dts, "fan" in modules)
                    self.assertEqual("kmod-hwmon-gpiofan" in profile, "fan" in modules)
                    self.assertEqual("kmod-leds-lp5569" in profile, "led" in modules)

                    self.assertEqual("bluez-utils" in profile, "bluetooth" in modules)
                    self.assertEqual("ucode-mod-digest" in profile, "wifi160" in modules or "diagnostics" in modules)
                    diag = root / BASE_FILES / "usr/bin/nbg7815-diag"
                    self.assertEqual(diag.is_file(), "diagnostics" in modules)
                    for feature, service in (("wifi160", "wifi"), ("bluetooth", "bluetooth")):
                        init = root / BASE_FILES / f"etc/init.d/nbg7815-{service}"
                        self.assertEqual(init.exists(), feature in modules)
                        if init.exists():
                            self.assertTrue(init.stat().st_mode & 0o111)
                            subprocess.run(["sh", "-n", init], check=True)

    def test_conflict(self) -> None:
        """An incompatible package definition must leave the board unchanged."""
        (self.root / LEDS).write_text("unexpected content")
        with self.assertRaises(subprocess.CalledProcessError):
            apply_modules(self.root, ["fan", "led"], False)
        self.assertEqual((self.root / DTS).read_bytes(), (Path("openwrt") / DTS).read_bytes())
