"""Integration tests against a pristine checkout in openwrt/."""

from itertools import combinations
from pathlib import Path
import json
import os
import shutil
import subprocess
import re
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import BASE_FILES, DEFAULT_ON, OPT_IN, PROFILE, SWITCHES, apply_modules

GENERATOR = "package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc"
DTS = "target/linux/qualcommax/files/arch/arm64/boot/dts/qcom/ipq8074-nbg7815.dts"
LEDS = "package/kernel/linux/modules/leds.mk"


class ModulesTest(unittest.TestCase):
    def setUp(self) -> None:
        """Copy only the files touched by the backports."""
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        for name in (PROFILE, GENERATOR, DTS, LEDS, "package/base-files/files/lib/preinit/80_mount_root", "package/base-files/files/etc/diag.sh"):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path("openwrt") / name, dest)

    def test_build_defaults(self) -> None:
        """Compare actual make selections with the manual workflow on clean trees."""
        workflow = Path(".github/workflows/build.yml").read_text()
        inputs = workflow.split("    inputs:\n", 1)[1].split("permissions:", 1)[0]
        defaults = {}
        for name, block in re.findall(r"^      (\w+):\n((?:        .*\n)+)", inputs, re.M):
            value = re.search(r"^        default: (.+)$", block, re.M)
            if value:
                defaults[name.upper()] = value[1].strip("'")
        switches = {name.upper() for name in (*SWITCHES, *DEFAULT_ON, *OPT_IN)}
        switches.remove("LUCI")
        self.assertEqual(set(defaults), switches | {"LUCI_CONTROLS", "WIFI", "FAN_PROFILE",
                                                     "STEERING", "ADAPTIVE", "COUNTRY", "VERSION"})
        reports = []
        for mode, options in (("local", {}), ("actions", defaults)):
            with self.subTest(mode=mode), TemporaryDirectory() as tmp:
                root = Path(tmp) / "openwrt"
                shutil.copytree(self.root, root)
                report = root / "report"
                env = {"PATH": os.environ["PATH"], "G5_REPORT": str(report), **options}
                subprocess.run(["make", "apply", f"OPENWRT_DIR={root}"], env=env, check=True)
                reports.append(report.read_text())
        self.assertEqual(reports[0], reports[1])

    def test_wifi_firmware_default_and_opt_out(self) -> None:
        """Check the Makefile override and preserve the upstream firmware recipe."""
        recipe = Path("package/firmware/ath11k-firmware/Makefile")
        upstream = (Path("openwrt") / recipe).read_bytes()
        for mode in ("default", "stock"):
            with self.subTest(mode=mode), TemporaryDirectory() as tmp:
                root = Path(tmp) / "openwrt"
                shutil.copytree(self.root, root)
                (root / recipe).parent.mkdir(parents=True)
                (root / recipe).write_bytes(upstream)
                env = {"PATH": os.environ["PATH"], "G5_REPORT": str(root / "report")}
                command = ["make", "apply", f"OPENWRT_DIR={root}"]
                if mode == "stock":
                    command.append("ATH212=false")
                subprocess.run(command, env=env, check=True)
                selected = (root / "report").read_text().splitlines()[0].split()
                self.assertEqual("ath212" in selected, mode == "default")
                self.assertEqual((root / recipe).read_bytes(), upstream)
                custom = root / "package/ath11k-firmware-ipq8074-g5/Makefile"
                self.assertEqual(custom.exists(), mode == "default")
                profile = (root / PROFILE).read_text().split("define Device/zyxel_nbg7815")[1].split("endef")[0]
                self.assertEqual("-ath11k-firmware-ipq8074" in profile.split(), mode == "default")
                self.assertEqual("ath11k-firmware-ipq8074-g5" in profile.split(), mode == "default")

    def test_combinations(self) -> None:
        """Every selection must work without changing unrelated devices."""
        modules_available = (*SWITCHES, "wifi160", "cpufreq", "steering")
        for size in range(len(modules_available) + 1):
            for modules in combinations(modules_available, size):
                with self.subTest(modules=modules):
                    root = self.root / str(modules)
                    for name in (PROFILE, GENERATOR, DTS, LEDS, "package/base-files/files/lib/preinit/80_mount_root", "package/base-files/files/etc/diag.sh"):
                        (root / name).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(self.root / name, root / name)
                    apply_modules(root, list(modules), True)
                    self.assertEqual((root / DTS).read_bytes(), (self.root / DTS).read_bytes())
                    apply_modules(root, list(modules), False)
                    dts = (root / DTS).read_text()
                    profile = (root / PROFILE).read_text().split("define Device/zyxel_nbg7815\n")[1].split("endef")[0]
                    self.assertEqual(dts.count('compatible = "ti,lp5569"'), 3 if "led" in modules else 0)
                    self.assertEqual(dts.count('compatible = "ti,tmp103"'), 2 if "thermal" in modules else 1)
                    self.assertEqual('gpio-export,name = "fan"' in dts, "fan" in modules)
                    self.assertNotIn("kmod-hwmon-gpiofan", profile)
                    self.assertEqual((root / BASE_FILES / "sbin/fanctld").exists(), "fan" in modules)
                    self.assertEqual("kmod-leds-lp5569" in profile, "led" in modules)

                    self.assertEqual("nbg7815-bluetooth" in profile, "bluetooth" in modules)
                    agent = "bluetooth" in modules and "luci" in modules
                    self.assertEqual("nbg7815-pair" in profile, agent)
                    self.assertEqual((root / "package/nbg7815-pair/src/agent.c").is_file(), agent)
                    self.assertEqual((root / "package/nbg7815-bluetooth-firmware/Makefile").exists(), "bluetooth" in modules)
                    bt = root / "package/nbg7815-bluetooth/files"
                    self.assertEqual((bt / "usr/libexec/nbg7815-bt").exists(), "bluetooth" in modules)
                    self.assertEqual("ucode-mod-digest" in profile, "wifi160" in modules or "diagnostics" in modules)
                    base = root / BASE_FILES
                    controls = base / "etc/config/nbg7815"
                    self.assertEqual((base / "lib/nbg7815-cpu.sh").exists(), "cpufreq" in modules)
                    steering = base / "etc/uci-defaults/98_nbg7815_steering"
                    self.assertEqual(steering.exists(), "steering" in modules)
                    hardware = any(name in modules for name in ("fan", "led", "cpufreq"))
                    hardware |= "bluetooth" in modules and "luci" in modules
                    self.assertEqual(controls.exists(), hardware)
                    if hardware:
                        config = controls.read_text()
                        self.assertEqual("config rgb" in config, "led" in modules)
                        self.assertEqual("profile 'balanced'" in config, "fan" in modules)
                        self.assertEqual("config cpufreq" in config, "cpufreq" in modules)
                        self.assertTrue((base / "etc/init.d/nbg7815").stat().st_mode & 0o111)
                    ui = hardware and "luci" in modules
                    menu = base / "usr/share/luci/menu.d/nbg7815.json"
                    self.assertEqual(menu.exists(), ui)
                    if ui:
                        page = json.loads(menu.read_text())["admin/system/nbg7815"]
                        view = page["action"]["path"] + ".js"
                        source = (base / "www/luci-static/resources/view" / view).read_text()
                        self.assertEqual(source, (Path("modules/luci/www/luci-static/resources/view") / view).read_text())
                        self.assertEqual((base / "usr/share/nbg7815/features").read_text().split(), list(modules))
                        acl = json.loads((base / "usr/share/rpcd/acl.d/nbg7815.json").read_text())
                        self.assertEqual(acl["nbg7815"]["write"]["uci"], ["nbg7815"])
                        self.assertNotIn("/usr/libexec/nbg7815-bt", acl["nbg7815"]["read"]["file"])
                        self.assertEqual(acl["nbg7815"]["write"]["file"]["/usr/libexec/nbg7815-bt"], ["exec"])
                    diag = root / BASE_FILES / "usr/bin/nbg7815-diag"
                    self.assertEqual(diag.is_file(), "diagnostics" in modules)
                    for feature, service in (("wifi160", "wifi"), ("bluetooth", "bluetooth")):
                        init = (bt if feature == "bluetooth" else base) / f"etc/init.d/nbg7815-{service}"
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

    def test_optional_modules(self) -> None:
        """PWM and storage must apply cleanly twice without duplicating package lists."""
        config = Path("target/linux/qualcommax/ipq807x/config-default")
        (self.root / config).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path("openwrt") / config, self.root / config)
        modules = ["extended_storage", "fan", "pwm", "led", "thermal"]
        apply_modules(self.root, modules, False)
        patch = "package/system/fstools/patches/990-nbg7815-direct.patch"
        self.assertEqual((self.root / patch).read_bytes(),
                         Path("modules/storage-fstools/990-nbg7815-direct.patch").read_bytes())
        self.assertTrue((self.root / BASE_FILES / "lib/nbg7815-direct").stat().st_mode & 0o111)
        apply_modules(self.root, modules, False)
        self.assertEqual((self.root / PROFILE).read_text().count("kmod-gpio-pwm"), 1)
        self.assertTrue((self.root / BASE_FILES / "usr/sbin/nbg7815-extroot").is_file())
        self.assertFalse((self.root / BASE_FILES / "sbin/fanctld").exists())
        self.assertIn("cluster_full", (self.root / DTS).read_text())
        self.assertEqual((self.root / DTS).read_text().count('bootargs-append = " fstools_ignore_partname=1";'), 1)
        with self.assertRaises(ValueError):
            apply_modules(self.root, ["pwm"], True)
