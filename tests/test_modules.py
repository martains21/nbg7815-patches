"""Integration tests against a pristine checkout in openwrt/."""

from itertools import combinations
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import PROFILE, apply_modules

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
        for size in range(4):
            for modules in combinations(("led", "fan", "thermal"), size):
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

    def test_conflict(self) -> None:
        """An incompatible package definition must leave the board unchanged."""
        (self.root / LEDS).write_text("unexpected content")
        with self.assertRaises(subprocess.CalledProcessError):
            apply_modules(self.root, ["fan", "led"], False)
        self.assertEqual((self.root / DTS).read_bytes(), (Path("openwrt") / DTS).read_bytes())
