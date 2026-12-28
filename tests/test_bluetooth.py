"""Exercise asynchronous Bluetooth management without accessing a real controller."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest


class BluetoothTest(unittest.TestCase):
    def setUp(self) -> None:
        """Isolate runtime files, the UART service and BlueZ."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.helper = self.root / "bt"
        source = Path("package/nbg7815-bluetooth/files/usr/libexec/nbg7815-bt").read_text()
        source = source.replace("/var/run/nbg7815-bt", "./state").replace("/sys/class/bluetooth/hci0", "./adapter")
        source = source.replace("/etc/init.d/nbg7815-bluetooth", "./service")
        source = source.replace("/usr/libexec/rpcd/nbg7815.pair", "./ctl")
        self.helper.write_text(source.replace("bluetoothctl ", "./ctl "))
        for name, commands in (
            ("service", 'case "$1" in start) mkdir adapter ;; stop) rmdir adapter ;; esac'),
            ("ctl", """case "$*" in
                *show) echo 'Powered: yes' ;;
                *'scan on') echo 'Discovery started' ;;
                *'pair 01:23:45:67:89:AB') echo 'Pairing successful' ;;
                *'remove 01:23:45:67:89:AB') echo 'Device has been removed' ;;
                *) exit 1 ;;
            esac"""),
        ):
            target = self.root / name
            target.write_text("#!/bin/sh\n" + commands + "\n")
            target.chmod(0o755)

    def invoke(self, *args: str, expected: int = 0) -> str:
        """Run one RPC command and check its immediate exit status."""
        result = subprocess.run(["sh", self.helper, *args], cwd=self.root, capture_output=True,
                                text=True, timeout=3)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stdout.strip()

    def finish(self, *args: str) -> str:
        """Wait for a short mocked radio operation and read the resulting status."""
        self.invoke(*args)
        for _ in range(100):
            status = self.invoke("status")
            if status != "busy":
                return status
            time.sleep(0.02)
        self.fail("Bluetooth operation did not release its lock")

    def test_session(self) -> None:
        """A failed pairing must be visible and allow a subsequent retry."""
        mac = "01:23:45:67:89:AB"
        self.assertEqual(self.invoke("status"), "off")
        self.assertEqual(self.finish("on"), "on")
        self.assertEqual(self.finish("scan"), "on")
        self.assertEqual(self.finish("pair", "01:23:45:67:89:AC"), "on\npair")
        self.assertEqual(self.finish("pair", mac), "on")
        self.assertEqual(self.finish("remove", mac), "on")
        self.assertEqual(self.finish("off"), "off")

    def test_reject(self) -> None:
        """Reject unknown commands, malformed addresses and concurrent changes."""
        self.invoke("trust", expected=2)
        self.invoke("pair", "01:23:45:67:89:ZZ", expected=2)
        self.invoke("remove", "--help", expected=2)
        self.invoke("scan", "on", expected=2)
        (self.root / "state/busy").mkdir()
        self.invoke("scan", expected=3)
