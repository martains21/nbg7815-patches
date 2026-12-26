"""Validate the NBG7815 tuning scripts against simulated Linux and UCI state."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class GovernorTest(unittest.TestCase):
    def setUp(self) -> None:
        """Model two independent CPU policies with kernel-provided limits."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.policies = (self.root / "policy0", self.root / "policy2")
        for policy in self.policies:
            policy.mkdir()
            (policy / "scaling_available_governors").write_text("performance schedutil\n")
            (policy / "scaling_governor").write_text("schedutil\n")
            (policy / "scaling_min_freq").write_text("1017600\n")
            (policy / "scaling_max_freq").write_text("2208000\n")

    def apply(self, governor: str) -> int:
        """Execute the actual policy handler on the fixture and return its status."""
        source = Path("modules/cpufreq/lib/nbg7815-cpu.sh").read_text()
        script = source.replace("/sys/devices/system/cpu/cpufreq/", "./") + """
. "$1"
config cpufreq cpu
option governor "$2"
apply_cpu_policy
"""
        functions = Path("openwrt/package/base-files/files/lib/functions.sh").resolve()
        return subprocess.run(["bash", "-c", script, "test", functions, governor],
                              cwd=self.root, capture_output=True).returncode

    def test_change_and_restore(self) -> None:
        """Keep both frequency limits unchanged across governor switches."""
        for governor in ("performance", "schedutil"):
            self.assertEqual(self.apply(governor), 0)
            for policy in self.policies:
                self.assertEqual((policy / "scaling_governor").read_text().strip(), governor)
                self.assertEqual((policy / "scaling_min_freq").read_text(), "1017600\n")
                self.assertEqual((policy / "scaling_max_freq").read_text(), "2208000\n")

    def test_unsupported(self) -> None:
        """Unsupported choices must not change even the first policy."""
        (self.policies[1] / "scaling_available_governors").write_text("schedutil\n")
        for governor in ("performance", "unknown"):
            self.assertNotEqual(self.apply(governor), 0)
            self.assertEqual((self.policies[0] / "scaling_governor").read_text(), "schedutil\n")


class SteeringTest(unittest.TestCase):
    def test_defaults(self) -> None:
        """Set all-CPU steering only for new NBG7815 installs with no explicit choice."""
        source = Path("modules/steering/etc/uci-defaults/98_nbg7815_steering").read_text()
        hook = Path("modules/steering/lib/preinit/82_nbg7815_steering").read_text()
        source = (hook + "\n" + source).replace("/tmp/nbg7815-new-network", "./new-network")
        source = source.replace("/etc/config/network", "./network")
        source = source.replace("/sysupgrade.tgz", "./backup").replace("/tmp/sysupgrade.tar", "./restore")
        script = """
board_name() { echo "$board"; }
uci() {
    case "$1:$2:$3" in
        '-q:get:network.@globals[0].packet_steering') [ -n "$existing" ] ;;
        '-q:get:network.@globals[0]') return 0 ;;
        set:*) echo "$2" ;;
        *) exit 5 ;;
    esac
}
boot_hook_add() { "$2"; }
board=$1 existing=$2
""" + source
        with TemporaryDirectory() as root:
            for board, existing, backup, expected in (
                ("zyxel,nbg7815", "", "", "network.@globals[0].packet_steering=2"),
                ("zyxel,nbg7815", "0", "", ""), ("zyxel,nbg7815", "1", "", ""),
                ("another-board", "", "", ""), ("zyxel,nbg7815", "", "backup", ""),
                ("zyxel,nbg7815", "", "restore", ""), ("zyxel,nbg7815", "", "network", ""),
            ):
                Path(root, "new-network").unlink(missing_ok=True)
                if backup:
                    Path(root, backup).write_text("saved")
                result = subprocess.run(["sh", "-c", script, "test", board, existing],
                                        cwd=root, text=True, capture_output=True, check=True)
                self.assertEqual(result.stdout.strip(), expected)
                if backup:
                    Path(root, backup).unlink()
