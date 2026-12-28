"""Exercise the 0.9 tuning options without changing the host or router."""

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import BASE_FILES, DEFAULT_ON, PROFILE, apply_modules, steering_module

DTS = "target/linux/qualcommax/files/arch/arm64/boot/dts/qcom/ipq8074-nbg7815.dts"
FW = "package/firmware/ath11k-firmware/Makefile"
ADAPTIVE = Path("modules/adaptive/usr/libexec/platform/nbg7815-adaptive.uc")


class TuningTest(unittest.TestCase):
    def setUp(self) -> None:
        """Create an independent tree for each experiment."""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_idle_default(self) -> None:
        """Both default configurations enable the OPP independently of PWM."""
        self.assertIn("idle800", DEFAULT_ON)
        build = Path(".github/workflows/build.yml").read_text()
        option = build.split("      idle800:", 1)[1].split("      diagnostics:", 1)[0]
        self.assertIn("default: true", option)
        self.assertIn("github.event_name != 'workflow_dispatch' || inputs.idle800", build)
        for name in (PROFILE, DTS):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path("openwrt") / name, path)
        apply_modules(self.root, ["idle800"], False)
        self.assertEqual((self.root / DTS).read_text().count("opp-800000000"), 1)

    def test_patch_set(self) -> None:
        """Combine the experimental changes and apply twice without duplication."""
        for name in (PROFILE, DTS, FW, "target/linux/qualcommax/ipq807x/config-default"):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path("openwrt") / name, dest)
        modules = ["fan", "pwm", "softflow", "adaptive", "ath212", "idle800", "ethernet_diag"]
        for check in (True, False, False):
            apply_modules(self.root, modules, check)
        self.assertEqual((self.root / DTS).read_text().count("opp-800000000"), 1)
        self.assertIn("IPQ8074/hw2.0/testing/2.12/", (self.root / "package/ath11k-firmware-ipq8074-g5/Makefile").read_text())
        self.assertIn("ethtool-full", (self.root / PROFILE).read_text())
        base = self.root / BASE_FILES
        self.assertTrue((base / "lib/preinit/82_nbg7815_steering").exists())
        self.assertTrue((base / "usr/libexec/platform/packet-steering.sh").stat().st_mode & 0o111)
        self.assertFalse((base / "etc/uci-defaults/98_nbg7815_steering").exists())

    def test_adaptive_default(self) -> None:
        """Check automatic builds, explicit opt-out and manual overrides."""
        self.assertEqual(steering_module("auto", None), "adaptive")
        self.assertEqual(steering_module("auto", "true"), "adaptive")
        self.assertIsNone(steering_module("auto", "false"))
        self.assertIsNone(steering_module("stock", None))
        self.assertEqual(steering_module("stock", "true"), "adaptive")
        self.assertEqual(steering_module("all", "true"), "steering")
        self.assertEqual(steering_module("disabled", "true"), "steering_off")
        with self.assertRaises(ValueError):
            steering_module("auto", "bad")

    def test_runtime_policy(self) -> None:
        """Check UCI precedence and the fallback if the adaptive script returns an error."""
        script = (ADAPTIVE.parent / "packet-steering.sh").read_text()
        script = script.replace("/usr/libexec/platform/nbg7815-adaptive.uc", "adaptive")
        script = script.replace("exec /usr/libexec/network/packet-steering.uc", "stock")
        script = script.replace("/tmp/sysinfo/board_name", "board")
        (self.root / "board").write_text("zyxel,nbg7815")
        script = """
uci() { echo 256; }
logger() { :; }
adaptive() { echo "adaptive $*"; return "$status"; }
stock() { echo "stock $*"; }
status=$2
""" + script
        for mode, status, expected in (("", "0", "adaptive -l 256"), ("1", "0", "adaptive -l 256 1"),
                                        ("0", "0", "stock -l 256 0"), ("2", "0", "stock -l 256 2"),
                                        ("1", "1", "adaptive -l 256 1\nstock -l 256 1")):
            output = subprocess.check_output(["sh", "-c", script, "test", mode, status],
                                             cwd=self.root, text=True)
            self.assertEqual(output.strip(), expected)

    def test_modes(self) -> None:
        """Reject contradictory defaults and support explicit RPS disable."""
        for choice in ("steering", "steering_off"):
            with self.assertRaisesRegex(ValueError, "STEERING"):
                apply_modules(self.root, ["adaptive", choice], True)
        apply_modules(self.root, ["steering_off"], False)
        path = self.root / BASE_FILES / "etc/uci-defaults/98_nbg7815_steering"
        self.assertIn("packet_steering=0", path.read_text())

    def test_flow(self) -> None:
        """Preserve restored and customized firewall configurations."""
        source = Path("modules/softflow/etc/uci-defaults/98_nbg7815_softflow").read_text()
        script = """
board_name() { echo zyxel,nbg7815; }
uci() {
    case "$1:$3" in
        '-q:firewall.@defaults[0]') return 0 ;;
        -q:*) [ "$3" = "$existing" ] ;;
        set:*) echo "$2" ;;
    esac
}
existing=$1
""" + source.replace("/tmp/nbg7815-new-network", "new").replace("/rom/etc/config/firewall", "rom").replace("/etc/config/firewall", "fw")
        for fresh, changed, existing, expected in (
            (True, False, "", "firewall.@defaults[0].flow_offloading=1"),
            (True, True, "", ""), (False, False, "", ""),
            (True, False, "firewall.@defaults[0].flow_offloading", ""),
            (True, False, "firewall.@defaults[0].flow_offloading_hw", ""),
        ):
            (self.root / "rom").write_text("stock")
            (self.root / "fw").write_text("custom" if changed else "stock")
            marker = self.root / "new"
            if fresh:
                marker.touch()
            else:
                marker.unlink(missing_ok=True)
            result = subprocess.check_output(["sh", "-c", script, "test", existing], cwd=self.root, text=True)
            self.assertEqual(result.strip(), expected)

    @unittest.skipUnless(shutil.which("ucode"), "requires ucode")
    def test_edma(self) -> None:
        """Verify that shared EDMA on CPU3 leaves CPUs 0–2 for RPS and respects changes."""
        for cpu in range(4):
            path = self.root / f"sys/bus/cpu/devices/cpu{cpu}/topology"
            path.mkdir(parents=True)
            (path / "core_id").write_text(str(cpu))
        dev = self.root / "sys/class/net/wan"
        (dev / "device/of_node").mkdir(parents=True)
        (dev / "device/of_node/compatible").write_bytes(b"qcom,nss-dp\\0")
        (dev / "device/driver").symlink_to("nss-dp")
        queue = dev / "queues/rx-0"
        queue.mkdir(parents=True)
        (queue / "rps_cpus").touch()
        (self.root / "proc/irq/48").mkdir(parents=True)
        (self.root / "proc/interrupts").write_text(" 48: 0 0 0 2 GIC-0 377 Level edma_rxdesc\\n")
        source = ADAPTIVE.read_text().replace("/sys/", "./sys/").replace("/proc/", "./proc/")
        (self.root / "test.uc").write_text(source)
        for cpu, mask in ((3, "7"), (0, "e")):
            (self.root / "proc/irq/48/effective_affinity_list").write_text(str(cpu))
            subprocess.run(["ucode", "test.uc"], cwd=self.root, check=True)
            self.assertEqual((queue / "rps_cpus").read_text(), mask)
