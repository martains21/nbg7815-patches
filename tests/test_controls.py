"""Run the actual init script with OpenWrt config functions and simulated sysfs."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.modules import control_files


class ControlsTest(unittest.TestCase):
    def setUp(self) -> None:
        """Create a CPU zone with both a critical trip and a linked active trip."""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.zone = self.root / "thermal/thermal_zone3"
        self.group = self.root / "leds/nbg7815:led7"
        (self.zone / "cdev5").mkdir(parents=True)
        self.group.mkdir(parents=True)
        for name, value in (
            ("type", "cluster-thermal"), ("cdev5/type", "gpio-fan"),
            ("cdev5_trip_point", "2"), ("trip_point_0_type", "critical"),
            ("trip_point_0_temp", "110000"), ("trip_point_2_type", "active"),
            ("trip_point_2_temp", "65000"), ("trip_point_2_hyst", "7000"),
        ):
            (self.zone / name).write_text(value + "\n")
        (self.group / "multi_index").write_text("green blue red\n")
        (self.group / "max_brightness").write_text("255\n")
        (self.group / "multi_intensity").write_text("0 0 0\n")
        (self.group / "brightness").write_text("0\n")

    def reload(self, profile: str, brightness: str = "25") -> int:
        """Apply UCI values via the reload entrypoint and return the exit code."""
        service = Path("modules/controls/etc/init.d/nbg7815").read_text()
        panel = Path("modules/led/usr/libexec/nbg7815-panel").read_text().split('main "$@"')[0]
        script = (service + panel).replace("/sys/class/", "./").replace("/tmp/nbg7815-", "./nbg7815-") + """
. "$1"
board_name() { echo zyxel,nbg7815; }
config_load() {
    config cooling fan
    option profile "$TEST_PROFILE"
    config rgb bar
    option color purple
    option brightness "$TEST_BRIGHTNESS"
}
TEST_PROFILE=$2
TEST_BRIGHTNESS=$3
start_service || exit 1
load_settings && render manual
"""
        functions = Path("openwrt/package/base-files/files/lib/functions.sh").resolve()
        result = subprocess.run(["bash", "-c", script, "test", functions, profile, brightness],
                                cwd=self.root, capture_output=True, text=True)
        return result.returncode

    def test_profiles(self) -> None:
        """Leave the critical trip alone and honor the controller channel order."""
        for profile, value in (("silent", "75000"), ("performance", "55000"), ("balanced", "65000")):
            self.assertEqual(self.reload(profile), 0)
            self.assertEqual((self.zone / "trip_point_2_temp").read_text().strip(), value)
            self.assertEqual((self.zone / "trip_point_0_temp").read_text().strip(), "110000")
        self.assertEqual((self.group / "multi_intensity").read_text().strip(), "0 255 255")
        self.assertEqual((self.group / "brightness").read_text().strip(), "63")
        self.assertEqual(self.reload("balanced", "0"), 0)
        self.assertEqual((self.group / "brightness").read_text().strip(), "0")

    def test_bad_values(self) -> None:
        """Reject unknown profiles and out-of-range brightness before writing."""
        self.assertNotEqual(self.reload("unknown", "101"), 0)
        self.assertEqual((self.zone / "trip_point_2_temp").read_text(), "65000\n")
        self.assertEqual((self.group / "brightness").read_text(), "0\n")
        with self.assertRaises(ValueError):
            control_files(["fan"], "unknown")

    def test_wrong_binding(self) -> None:
        """Refuse to change a critical trip even if the driver points at it."""
        (self.zone / "cdev5_trip_point").write_text("0\n")
        self.assertNotEqual(self.reload("silent"), 0)
        self.assertEqual((self.zone / "trip_point_0_temp").read_text(), "110000\n")

    def test_restore_sections(self) -> None:
        """Restore newly enabled features without replacing existing UCI sections."""
        script = Path("modules/controls/etc/uci-defaults/98_nbg7815_controls").read_text()
        script = script.replace("/rom/etc/config/nbg7815", "defaults")
        (self.root / "defaults").touch()
        mock = """
board_name() { echo zyxel,nbg7815; }
uci() {
    case "$1:$2" in
        -q:get) [ "$3" = "$saved" ] ;;
        -q:-c)
            case "$5" in
                nbg7815.bar) echo rgb ;;
                nbg7815.fan) echo cooling ;;
                nbg7815.fan.profile) echo silent ;;
                *) echo default ;;
            esac ;;
        set:*) echo "$2" ;;
        *) exit 5 ;;
    esac
}
saved=$1
"""
        for saved, expected in (("bar", "fan.profile=silent"), ("fan", "bar.mode=default")):
            output = subprocess.check_output(["sh", "-c", mock + script, "test", "nbg7815." + saved],
                                             cwd=self.root, text=True)
            self.assertIn("nbg7815." + expected, output)
            self.assertNotIn("nbg7815." + saved, output)
