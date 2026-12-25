"""Compile the board cooling bindings for each fan and sensor combination."""

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import PROFILE, apply_modules

QCOM = Path("target/linux/qualcommax/files/arch/arm64/boot/dts/qcom")
BOARD = QCOM / "ipq8074-nbg7815.dts"


@unittest.skipUnless(shutil.which("dtc") and shutil.which("cc"), "Requires dtc and a C preprocessor")
class CoolingTest(unittest.TestCase):
    def test_bindings(self) -> None:
        """Check each active fan map and preserve existing WCSS critical trips."""
        for pwm in (False, True):
            for thermal in (False, True):
                with self.subTest(pwm=pwm, thermal=thermal), TemporaryDirectory() as temp:
                    root = Path(temp)
                    for name in (BOARD, PROFILE, "target/linux/qualcommax/ipq807x/config-default"):
                        dest = root / name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(Path("openwrt") / name, dest)
                    modules = ["fan"]
                    if pwm:
                        modules.append("pwm")
                    if thermal:
                        modules.append("thermal")
                    apply_modules(root, modules, False)
                    board = (root / BOARD).read_text()
                    self.assertEqual("g5_aux: tmp103@70" in board, thermal)
                    if not pwm:
                        self.assertIn('gpio-export,name = "fan"', board)
                        self.assertNotIn("G5_FULL_SPEED", board)
                        continue
                    preamble = """
/dts-v1/;
/ {
    aqr113c: phy {};
    blsp1_i2c2: i2c { tmp103@70 { compatible = "ti,tmp103"; }; };
    fan: fan { #cooling-cells = <2>; };
    thermal-zones {
        wcss-phya0-thermal {
            trips { original-critical { temperature = <110000>; type = "critical"; }; };
        };
        cluster_thermal: cluster-thermal {};
    };
};
#define THERMAL_NO_LIMIT 0xffffffff
"""
                    if thermal:
                        preamble += '#define G5_SECOND_TMP103\n/ { g5_aux: aux { #thermal-sensor-cells = <0>; }; };\n'
                    source = preamble + board[board.index("#define G5_FULL_SPEED"):]
                    expanded = subprocess.check_output(
                        ["cc", "-E", "-P", "-x", "assembler-with-cpp", "-"], cwd=root / QCOM,
                        input=source, text=True)
                    count = 6 if thermal else 5
                    level = 2 if pwm else 1
                    self.assertEqual(expanded.count(f"cooling-device = <&fan {level} {level}>;"),
                                     count + int(pwm))
                    result = subprocess.check_output(["dtc", "-q", "-I", "dts", "-O", "dts"],
                                                     input=expanded, text=True)
                    self.assertIn("original-critical", result)
                    self.assertEqual("g5-aux {" in result, thermal)
                    self.assertEqual(result.count("fan-active {"), count)
