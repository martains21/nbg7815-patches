"""Exercise the real panel state machine with fake LED, clock and thermal inputs."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

PANEL = Path("modules/led/usr/libexec/nbg7815-panel")
FUNCTIONS = Path("openwrt/package/base-files/files/lib/functions.sh").resolve()
CONFIG = Path("modules/controls/etc/config/nbg7815").resolve()


class PanelTest(unittest.TestCase):
    def setUp(self) -> None:
        """Create a blue-first RGB controller and a fake CPU thermal zone."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.led = self.root / "leds/nbg7815:led1"
        self.led.mkdir(parents=True)
        for file, value in (("multi_index", "blue red green"), ("max_brightness", "255"),
                            ("multi_intensity", "0 0 0"), ("trigger", "none")):
            (self.led / file).write_text(value + "\n")
        zone = self.root / "thermal/thermal_zone0"
        zone.mkdir(parents=True)
        (zone / "type").write_text("cluster-thermal\n")
        (zone / "temp").write_text("50000\n")

    def run_panel(self, commands: str) -> list[str]:
        """Run shell functions without real network traffic or access to host LEDs."""
        code = PANEL.read_text().split('main "$@"')[0]
        code = code.replace(". /lib/functions.sh", ":").replace("/sys/class/", "./").replace("/tmp/nbg7815-", "./nbg7815-")
        code += """
. "$1"
config_load() { . "$SETTINGS"; }
SETTINGS=$2
date() { echo "$clock"; }
board_name() { echo zyxel,nbg7815; }
modprobe() { return 0; }
clock=12:00
load_settings || exit 2
reachable() { return "$failure"; }
failure=0 ticks=0 misses=0 hot=0
report() { cat nbg7815-panel; }
""" + commands
        result = subprocess.run(["bash", "-c", code, "test", FUNCTIONS, CONFIG],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_events(self) -> None:
        """Check all agreed colors and kernel timer settings."""
        events = [
            ("boot", "blue", 400, "255 0 0"), ("normal", "blue", 0, "255 0 0"),
            ("offline", "orange", 0, "0 255 85"), ("upgrade", "purple", 200, "255 255 0"),
            ("error", "red", 0, "0 255 0"), ("failsafe", "red", 100, "0 255 0"),
            ("hot", "orange", 250, "0 255 85"),
        ]
        for event, color, delay, channels in events:
            with self.subTest(event=event):
                self.assertEqual(self.run_panel(f"render {event} && report"), [f"{event}/{color}/25/{delay}"])
                self.assertEqual((self.led / "trigger").read_text().strip(), "timer" if delay else "none")
                self.assertEqual((self.led / "multi_intensity").read_text().strip(), channels)
                if delay:
                    for part in ("delay_on", "delay_off"):
                        self.assertEqual(int((self.led / part).read_text()), delay)

    def test_night(self) -> None:
        """Cover both boundaries, alert exceptions and a non-wrapping schedule."""
        self.assertEqual(self.run_panel("""
for clock in 22:59 23:00 00:00 06:59 07:00; do render normal; report; done
clock=02:00
for event in offline error hot upgrade failsafe; do render "$event"; report; done
night_hot=0
render hot; report
night_start=01:00 night_end=03:00 night_brightness=8
render normal; report
night_end=01:00
render normal; report
"""), ["normal/blue/25/0", "normal/blue/0/0", "normal/blue/0/0", "normal/blue/0/0",
       "normal/blue/25/0", "offline/orange/0/0", "error/red/25/0", "hot/orange/25/250",
       "upgrade/purple/25/200", "failsafe/red/25/100", "hot/orange/0/250", "normal/blue/8/0",
       "normal/blue/25/0"])

    def test_priority(self) -> None:
        """Debounce outages and prioritize upgrades over heat, errors and connectivity."""
        self.assertEqual(self.run_panel("""
failure=1
for n in 1 2 3 4; do update_state; report; done
touch nbg7815-error
update_state; report
for temp in 90000 86000 85000; do
    echo "$temp" > thermal/thermal_zone0/temp
    update_state; report
done
touch nbg7815-upgrade
render upgrade
update_state; report
"""), ["normal/blue/25/0"] * 3 + ["offline/orange/25/0", "error/red/25/0", "hot/orange/25/250",
       "hot/orange/25/250", "error/red/25/0", "upgrade/purple/25/200"])

    def test_override(self) -> None:
        """Honor per-state overrides and disable blinking when brightness is zero."""
        self.assertEqual(self.run_panel("""
config_set bar offline_color cyan
config_set bar offline_brightness 40
config_set bar offline_blink 500
render offline; report
clock=23:30
render offline; report
"""), ["offline/cyan/40/500", "offline/cyan/0/500"])
        self.assertEqual((self.led / "trigger").read_text().strip(), "none")
        self.assertEqual(int((self.led / "brightness").read_text()), 0)

    def test_boot_and_upgrade_hooks(self) -> None:
        """Use actual preinit and sysupgrade entry points with a simulated clock."""
        self.assertEqual(self.run_panel("""
clock=00:00
for event in preinit preinit_regular failsafe upgrade; do main "$event"; report; done
update_state; report
"""), ["boot/blue/25/400", "boot/blue/25/400", "failsafe/red/25/100",
       "upgrade/purple/25/200", "upgrade/purple/25/200"])

    def test_recovery(self) -> None:
        """Return to the normal state on a good probe, and flag a lost sensor."""
        self.assertEqual(self.run_panel("""
misses=2
update_state; report
echo invalid > thermal/thermal_zone0/temp
update_state; report
"""), ["normal/blue/25/0", "error/red/25/0"])

    def test_hot_board_sensor(self) -> None:
        """A hot board sensor keeps the alert active even with a cool CPU."""
        self.assertEqual(self.run_panel("""
mkdir -p hwmon/hwmon0
for temperature in 91000 87000 85000; do
    echo "$temperature" > hwmon/hwmon0/temp1_input
    update_state; report
done
"""), ["hot/orange/25/250", "hot/orange/25/250", "normal/blue/25/0"])
