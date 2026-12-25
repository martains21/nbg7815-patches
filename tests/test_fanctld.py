"""Exercise the actual fan daemon with simulated sysfs and a mock GPIO line."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class FanTest(unittest.TestCase):
    def setUp(self) -> None:
        """Use arbitrary zone numbers and two separate TMP103 chips."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for index, name in ((37, "cluster-thermal"), (15, "nss1-thermal"), (0, "wcss-phyb1-thermal")):
            zone = self.root / f"thermal/thermal_zone{index}"
            zone.mkdir(parents=True)
            (zone / "type").write_text(name + "\n")
            (zone / "temp").write_text("65000\n")
        for index, name in enumerate(("tmp103", "tmp103", "90000mdio108", "ath11k_hwmon", "ath11k_hwmon")):
            sensor = self.root / f"hwmon/hwmon{index}"
            sensor.parent.mkdir(exist_ok=True)
            if index >= 3:
                phy = self.root / f"phy{index - 3}/hwmon"
                phy.mkdir(parents=True)
                sensor.symlink_to(phy)
            else:
                sensor.mkdir()
            (sensor / "name").write_text(name + "\n")
            (sensor / "temp1_input").write_text("50000\n")

    def run_daemon(self, actions: str) -> list[str]:
        """Source OpenWrt UCI helpers, apply the legacy config and step through readings."""
        source = Path("modules/fanctld/sbin/fanctld").read_text().split('main "$@"')[0]
        source = source.replace(". /lib/functions.sh", '. "$1"').replace("/sys/class/", "./")
        source = source.replace("/tmp/nbg7815-", "./nbg7815-")
        source += """
config_load() {
    if [ "$1" = fanctld ]; then . "$legacy"
    else config cooling fan; option profile balanced; option board "$override"
    fi
}
fanctl() {
    case "$1" in
        status) echo "$gpio" ;;
        start) gpio=enable ;;
        stop) gpio=disable ;;
    esac
}
logger() { :; }
tick() { update_fan || exit 3; echo "$gpio"; }
legacy=$2
override=
load_config || exit 2
gpio=disable trip_hits=0 clr_hits=0
""" + actions
        result = subprocess.run(["bash", "-c", source, "test",
                                 Path("openwrt/package/base-files/files/lib/functions.sh").resolve(),
                                 Path("modules/fanctld/etc/config/fanctld").resolve()],
                                cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_hot_then_cool(self) -> None:
        """A neutral or opposite reading resets consecutive counters."""
        self.assertEqual(self.run_daemon("""
file=hwmon/hwmon3/temp1_input
echo 77000 > "$file"; tick; tick
echo 50000 > "$file"; tick
echo 77000 > "$file"; tick; tick; tick
echo 73000 > "$file"; tick
echo 72000 > "$file"; tick; tick; tick
"""), ["disable"] * 5 + ["enable"] * 4 + ["disable"])

    def test_inputs(self) -> None:
        """Every independent sensor can start cooling on its own."""
        for file, value in (("thermal/thermal_zone37/temp", 75000), ("thermal/thermal_zone15/temp", 75000),
                            ("thermal/thermal_zone0/temp", 75000), ("hwmon/hwmon0/temp1_input", 65000),
                            ("hwmon/hwmon1/temp1_input", 65000), ("hwmon/hwmon2/temp1_input", 77000),
                            ("hwmon/hwmon3/temp1_input", 77000), ("hwmon/hwmon4/temp1_input", 75000)):
            with self.subTest(file=file):
                previous = (self.root / file).read_text()
                self.assertEqual(self.run_daemon(f"echo {value} > {file}; tick; tick; tick"),
                                 ["disable", "disable", "enable"])
                (self.root / file).write_text(previous)

    def test_fail_safe(self) -> None:
        """Overrides, invalid readings and emergency temperatures bypass normal defaults."""
        self.assertEqual(self.run_daemon("""
override=55; load_config
echo 55000 > hwmon/hwmon0/temp1_input; tick; tick; tick
gpio=disable; echo 90000 > hwmon/hwmon0/temp1_input; tick
gpio=disable; echo invalid > hwmon/hwmon0/temp1_input; tick
gpio=disable; echo 50000 > hwmon/hwmon0/temp1_input
echo missing > thermal/thermal_zone37/type; tick
"""), ["disable", "disable", "enable", "enable", "enable", "enable"])
