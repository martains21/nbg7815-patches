"""Model the read-only post-install checks without connecting to a router."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class DeviceTest(unittest.TestCase):
    def setUp(self) -> None:
        """Create a disposable healthy board with the production default features."""
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for path, data in (
            ("tmp/sysinfo/board_name", "zyxel,nbg7815"),
            ("tmp/nbg7815-cooling", "98 enable balanced hot cpu"),
            ("proc/uptime", "100.25 90.0"),
            ("proc/mounts", "overlayfs / overlay rw,noatime,upperdir=/overlay/upper,workdir=/overlay/work 0 0\n"
                            "/dev/mmcblk0p10 /overlay ext4 rw,noatime 0 0"),
            ("proc/cmdline", "fstools_ignore_partname=1"),
            ("sys/block/mmcblk0/mmcblk0p10/start", "307234"),
            ("sys/block/mmcblk0/mmcblk0p10/size", "7098301"),
            ("sys/devices/system/cpu/cpufreq/policy0/scaling_available_frequencies", "800000 2208000"),
            ("etc/init.d/nbg7815-bluetooth", "#!/bin/sh"),
            ("www/luci-static/resources/view/system/nbg7815.js", "test"),
            ("usr/bin/nbg7815-diag", "#!/bin/sh\nexit 0"),
        ):
            self.write(path, data)
        for i in range(9):
            self.write(f"sys/class/leds/nbg7815:led{i}/multi_intensity", "0 0 0")

    def write(self, name: str, data: str) -> None:
        """Create a simulated file under the fixture root."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data + "\n")
        path.chmod(0o755)

    def probe(self, blocks: int = 887287, *, profile: str = 'auto-extroot') -> subprocess.CompletedProcess:
        """Run the production script against fixtures and stub the three system commands."""
        source = (Path(__file__).parent / "on_device.sh").read_text()
        for prefix in ("lib", "tmp", "sys", "proc", "etc", "usr", "www", "dev"):
            source = source.replace(" /" + prefix + "/", " ./" + prefix + "/")
        source = source.replace("\t/usr/bin/nbg7815-diag", "\t./usr/bin/nbg7815-diag")
        source = source.replace('"/overlay/$entry"', '"./overlay/$entry"')
        mock = """uci() { echo 2.0; }
ubus() { return 0; }
fanctl() { [ "$1" = status ] && echo enable; }
tune2fs() { printf 'Block count: %s\\nBlock size: 4096\\n' "$blocks"; }
"""
        return subprocess.run(["sh", "-c", f"blocks={blocks}\n" + mock + source, "probe", profile],
                              cwd=self.root, text=True, capture_output=True)

    def test_layout_b(self) -> None:
        """Require the full map and a native F2FS mount on the simulated board."""
        repo = Path(__file__).resolve().parents[2]
        layout = (repo / "installer/b/partitions").read_text()
        self.write("etc/g5-partitions", layout.rstrip())
        self.write("lib/g5-layout.sh", (repo / "installer/layout.sh").read_text().replace("/sys/", "./sys/"))
        disk = "sys/block/mmcblk0"
        self.write(f"{disk}/size", "7405568")
        self.write(f"{disk}/queue/logical_block_size", "512")
        for line in layout.splitlines():
            number, start, size, name = line.split()
            part = f"{disk}/mmcblk0p{number}"
            self.write(f"{part}/start", start)
            self.write(f"{part}/size", size)
            self.write(f"{part}/uevent", f"PARTNAME={name}")
        self.write("proc/cmdline", "fstools_partname_fallback_scan=1")
        self.assertIn("FAIL p10 mounted", self.probe(profile="layout-b").stdout)
        mounts = (self.root / "proc/mounts").read_text()
        self.write("proc/mounts", mounts.replace("ext4", "f2fs"))
        result = self.probe(profile="layout-b")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.write(f"{disk}/mmcblk0p1/uevent", "PARTNAME=rootfs_data")
        self.assertIn("FAIL B partition map", self.probe(profile="layout-b").stdout)

    def test_healthy(self) -> None:
        """A consistent system passes and emits no raw system identifiers."""
        result = self.probe()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_failures(self) -> None:
        """Detect a stale fan sample, accidental autostart, partial migration and undersized ext4."""
        self.write("tmp/nbg7815-cooling", "50 enable balanced idle")
        self.write("etc/rc.d/S99nbg7815-bluetooth", "")
        self.write("overlay/.g5-pending", "")
        result = self.probe(131072)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Failed checks: 4", result.stdout)
