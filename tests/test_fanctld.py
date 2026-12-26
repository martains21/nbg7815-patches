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
    else config cooling fan; option profile "$selected"; option board "$override"; option board_off "$stop"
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
uptime_seconds() { now=$clock; }
tick() { update_fan || exit 3; echo "$gpio"; clock=$((clock+5)); }
clock=1000 known=cluster-thermal selected=balanced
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
echo 78000 > "$file"; tick; tick
echo 50000 > "$file"; tick
echo 78000 > "$file"; tick; tick; tick
echo 76000 > "$file"; tick
clock=$((clock+120))
echo 75000 > "$file"; tick; tick; tick
echo 76000 > "$file"; tick
echo 75000 > "$file"; tick; tick; tick; tick; tick; tick
"""), ["disable"] * 5 + ["enable"] * 11 + ["disable"])

    def test_inputs(self) -> None:
        """Every independent sensor can start cooling on its own."""
        for file, value in (("thermal/thermal_zone37/temp", 75000), ("thermal/thermal_zone15/temp", 76000),
                            ("thermal/thermal_zone0/temp", 75000), ("hwmon/hwmon0/temp1_input", 65000),
                            ("hwmon/hwmon1/temp1_input", 65000), ("hwmon/hwmon2/temp1_input", 77000),
                            ("hwmon/hwmon3/temp1_input", 78000), ("hwmon/hwmon4/temp1_input", 75000)):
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
gpio=disable; echo 85000 > hwmon/hwmon0/temp1_input; tick
gpio=disable; echo invalid > hwmon/hwmon0/temp1_input; tick; tick; tick
gpio=disable; echo 50000 > hwmon/hwmon0/temp1_input
echo missing > thermal/thermal_zone37/type; tick
"""), ["disable", "disable", "enable", "enable", "disable", "disable", "enable", "enable"])

    def test_profiles(self) -> None:
        """Check each pair in the agreed order, explicit overrides and invalid ranges."""
        self.assertEqual(self.run_daemon("""
for selected in silent balanced performance; do
    load_config || exit 1
    echo "$cpu $nss $wcss $wifi0 $wifi1 $aqr $board"
done
override=68 stop=57; load_config; echo "$board"
stop=68; if load_config; then exit 1; fi
"""), [
            "78000:74000 79000:75000 78000:74000 80000:76000 78000:74000 80000:76000 68000:64000",
            "75000:72000 76000:73000 75000:72000 78000:75000 75000:72000 77000:74000 65000:62000",
            "70000:65000 71000:66000 70000:65000 73000:68000 70000:65000 72000:67000 60000:55000",
            "68000:57000"])

    def test_minimum_and_trigger(self) -> None:
        """An emergency start must last two minutes even if the next sample is cool."""
        self.assertEqual(self.run_daemon("""
echo 85000 > hwmon/hwmon3/temp1_input
tick; head -1 nbg7815-cooling
echo 50000 > hwmon/hwmon3/temp1_input
for i in 1 2 3 4 5 6; do tick; done
clock=1119; tick; head -1 nbg7815-cooling
clock=1120; tick
"""), ["enable", "1000 enable balanced emergency phy0 120 0 phy0"] +
            ["enable"] * 7 + ["1119 enable balanced minimum - 1 0 phy0", "disable"])

    def test_loss(self) -> None:
        """Filter isolated ath11k failures but detect a sensor that vanishes completely."""
        self.assertEqual(self.run_daemon("""
file=hwmon/hwmon4/temp1_input
echo -255000 > "$file"; tick
echo 66000 > "$file"; tick
echo -255000 > "$file"; tick
echo 66000 > "$file"; tick
mv "$file" gone; tick; tick; tick
head -1 nbg7815-cooling
"""), ["disable"] * 6 + ["enable", "1030 enable balanced fault phy1 120 0 phy1"])

    def test_cooling_status(self) -> None:
        """Never pass stale or mismatched daemon readings to LuCI."""
        helper = Path("modules/luci/usr/libexec/nbg7815-cooling").read_text()
        helper = helper.replace("[ -x /sbin/fanctld ]", "true").replace("/proc/uptime", "uptime")
        helper = helper.replace("/tmp/nbg7815-cooling", "snapshot")
        data = "1000 enable balanced hot phy0 105 0 phy0\nphy0 81000 78000 75000\n"
        (self.root / "snapshot").write_text(data)
        for seconds, state in ((1005, "enable"), (1005, "disable"), (1016, "enable")):
            (self.root / "uptime").write_text(f"{seconds}.17 0\n")
            output = subprocess.check_output(["sh", "-c", f"fanctl() {{ echo {state}; }}\n" + helper],
                                             cwd=self.root, text=True)
            if seconds == 1005 and state == "enable":
                self.assertEqual(output, data)
            else:
                self.assertIn("stale", output)

    def test_pwm_status(self) -> None:
        """Show the active PWM stage and bound sensor without writing to the kernel."""
        helper = Path("modules/luci/usr/libexec/nbg7815-cooling").read_text()
        helper = helper.replace("[ -x /sbin/fanctld ]", "false").replace("/proc/uptime", "uptime")
        helper = helper.replace("/sys/class/", "./")
        (self.root / "uptime").write_text("1250.10 0\n")
        zone = self.root / "thermal/thermal_zone37"
        (zone / "cdev5").mkdir()
        for name, value in (("cdev5/type", "pwm-fan"), ("cdev5/cur_state", 2),
                            ("cdev5_trip_point", 3), ("trip_point_3_type", "active"),
                            ("trip_point_3_temp", 80000), ("trip_point_3_hyst", 5000), ("temp", 82000)):
            (zone / name).write_text(f"{value}\n")
        output = subprocess.check_output(["sh", "-c", helper], cwd=self.root, text=True)
        self.assertIn("1250 pwm100 pwm hot cluster-thermal", output)
        self.assertIn("cluster-thermal 82000 80000 75000", output)
