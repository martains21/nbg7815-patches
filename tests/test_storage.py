"""Simulate extroot operations entirely inside a disposable directory."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class AutomaticStorageTest(unittest.TestCase):
    def setUp(self) -> None:
        """Model a stock GPT and an OEM file on the existing ext4 filesystem."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.volume = self.root / "volume"
        self.volume.mkdir()
        (self.volume / "oem").write_text("keep")
        for path, value in (
            ("tmp/sysinfo/board_name", "zyxel,nbg7815"),
            ("sys/block/mmcblk0/device/type", "MMC"),
            ("sys/block/mmcblk0/queue/logical_block_size", "512"),
            ("sys/block/loop0/loop/backing_file", "/dev/mmcblk0p4"),
            ("sys/class/block/mmcblk0p11/dev", "179:11"),
            ("proc/mounts", "/dev/loop0 ./tmp/overlay f2fs rw,noatime 0 0"),
            ("proc/self/mountinfo", "1 2 7:0 /"),
            ("dev/mmcblk0p11", ""),
            ("commands", ""),
        ):
            self.write(path, value)
        start = 34
        for index, (size, name) in enumerate((
            (16384, "rootfs_data"), (2048, "header"), (12288, "0:HLOS"),
            (122880, "rootfs"), (8192, "0:WIFIFW"), (2048, "header_1"),
            (12288, "0:HLOS_1"), (122880, "rootfs_1"), (8192, "0:WIFIFW_1"),
            (1048576, "nbg"), (5767168, "appdata")
        ), 1):
            directory = f"sys/block/mmcblk0/mmcblk0p{index}"
            self.write(directory + "/start", str(start))
            self.write(directory + "/size", str(size))
            self.write(directory + "/uevent", "PARTNAME=" + name)
            start += size

    def write(self, name: str, value: str) -> None:
        """Write a newline-terminated simulated kernel attribute."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n")

    def migrate(self, scenario: str = "normal") -> subprocess.CompletedProcess:
        """Run real checks and directory moves, substituting only system interfaces."""
        source = Path("modules/storage/usr/sbin/nbg7815-extroot").read_text()
        source = source.replace("[ -b ", "[ -f ")
        for prefix in ("tmp/", "sys/", "proc/", "overlay/", "dev/mmc"):
            source = source.replace(" /" + prefix, " ./" + prefix).replace('"/' + prefix, '"./' + prefix)
        source = source.replace("dev=/dev/mmc", "dev=./dev/mmc")
        mock = """
scenario=$1
G5_INSTALL=clean
G5_LOOP=/dev/loop0
shift
reboot() { exit 99; }
blkid() {
    case "$3" in
        TYPE) echo ext4 ;;
        LABEL) echo overlay ;;
        UUID) echo 11111111-2222-3333-4444-555555555555 ;;
        *) echo "$dev" ;;
    esac
}
sfdisk() { [ "$scenario" != invalid ]; }
e2fsck() {
    if [ "$1" = -fp ]; then
        echo precheck >> commands
        [ "$scenario" != early-uncorrected ] || return 4
    fi
    [ "$scenario" != dirty ]
}
resize2fs() { echo resize >> commands; [ "$scenario" != failed ]; }
mount() { echo "$*" >> commands; }
umount() { :; }
mktemp() { if [ "$1" = -d ]; then echo volume; else command mktemp "$@"; fi; }
rmdir() { if [ "$1" != volume ]; then command rmdir "$1"; fi; }
sync() { :; }
"""
        shell = ["busybox", "ash"] if os.getenv("G5_TEST_LINUX") == "1" else ["sh"]
        for stage in ("before", "early"):
            result = subprocess.run([*shell, "-c", mock + source, "test", scenario, stage],
                                    cwd=self.root, capture_output=True, text=True)
            if result.returncode:
                return result
        return result

    def test_refuse_intermediate_p11(self) -> None:
        """Simulate the previous auto-extroot layout, which must never be merged."""
        self.write("volume/.g5-owner", "nbg7815-v1 11111111-2222-3333-4444-555555555555")
        (self.volume / "upper").mkdir()
        (self.volume / "work").mkdir()

        result = self.migrate()
        self.assertIn("Unexpected overlay on factory p11", result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("commit fstab", (self.root / "commands").read_text())
        self.assertFalse((self.volume / ".g5-retired").exists())

    def test_refuse_unrecognized_factory_partition(self) -> None:
        """Geometry alone must not authorize rewriting an unknown layout."""
        self.write("sys/block/mmcblk0/mmcblk0p11/uevent", "PARTNAME=other")
        self.assertIn("Unexpected p11 name", self.migrate().stderr)

    def test_refuse_mounted_target(self) -> None:
        """An existing mount outside /overlay must also block writes to p10."""
        self.merged_layout()
        self.write("proc/self/mountinfo", "1 2 179:10 / /mnt/other rw")
        result = self.migrate()
        self.assertIn("Destination is mounted", result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("commit fstab", (self.root / "commands").read_text())

    def test_refuse_wrong_owner(self) -> None:
        """Do not adopt a p10 prepared for a different filesystem."""
        self.merged_layout()
        self.write("volume/.g5-owner", "nbg7815-v1 wrong")
        result = self.migrate()
        self.assertIn("Unknown overlay owner", result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.volume / "upper/old").is_file())

    def test_refuse_arbitrary_target(self) -> None:
        """The old manual entry point must not bypass partition checks."""
        script = Path("modules/storage/usr/sbin/nbg7815-extroot").resolve()
        result = subprocess.run(["sh", script, "enable", "invalid", "invalid"],
                                cwd=self.root, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected before", result.stderr)

    def finalize(self, scenario: str = "normal") -> int:
        """Run the actual cleanup against the temporary volume only."""
        service = Path("modules/storage/etc/init.d/nbg7815-finalize").read_text()
        service = service.replace("/overlay", "./volume").replace("/proc/", "./proc/").replace("/tmp/", "./tmp/")
        self.write("proc/mounts", "/dev/mmcblk0p10 ./volume ext4 rw,noatime 0 0\n"
                   "overlayfs / overlay rw,noatime,lowerdir=/,upperdir=./volume/upper,workdir=./volume/work 0 0")
        service += """
board_name() { echo zyxel,nbg7815; }
blkid() { echo 11111111-2222-3333-4444-555555555555; }
logger() { :; }
ubus() { [ "$status" = normal ]; }
status=$1
boot
"""
        return subprocess.run(["sh", "-c", service, "test", scenario], cwd=self.root).returncode

    def merged_layout(self) -> None:
        """Simulate the exact geometry of the existing merged router."""
        (self.root / "sys/block/mmcblk0/mmcblk0p11").rename(self.root / "unused")
        self.write("sys/block/mmcblk0/size", "7405568")
        self.write("sys/block/mmcblk0/mmcblk0p10/size", "7098301")
        self.write("sys/class/block/mmcblk0p10/dev", "179:10")
        self.write("dev/mmcblk0p10", "")
        self.write("volume/upper/old", "keep")
        (self.volume / "work").mkdir()
        (self.volume / "etc").mkdir()

    def empty_p10(self) -> None:
        """Model the freshly formatted overlay left by the old firmware."""
        self.merged_layout()
        (self.volume / "upper/old").unlink()
        (self.volume / "oem").unlink()
        for name in ("upper", "work", "etc"):
            (self.volume / name).rmdir()
        (self.volume / "lost+found").mkdir()

    def test_unknown_layout(self) -> None:
        """Reject a one-sector discrepancy before mounting anything."""
        self.write("sys/block/mmcblk0/mmcblk0p11/start", "1355811")
        self.assertIn("Unexpected p11 geometry", self.migrate().stderr)
        self.assertFalse((self.root / "commands").read_text().strip())

    def test_upgrade(self) -> None:
        """Keep old files isolated until fstools creates and confirms the new upper."""
        self.merged_layout()
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.volume / ".g5-retired/upper/old").exists())
        self.assertFalse((self.volume / "upper").exists())
        self.write("volume/upper/settings", "restored")
        (self.volume / "work").mkdir()
        self.assertNotEqual(self.finalize(), 0)
        (self.volume / ".g5-pending").unlink()
        self.assertNotEqual(self.finalize("failed"), 0)
        self.assertEqual(self.finalize(), 0)
        self.assertFalse((self.volume / ".g5-retired").exists())
        self.assertEqual((self.volume / "upper/settings").read_text(), "restored\n")
        self.assertEqual((self.volume / "oem").read_text().strip(), "keep")
        self.assertNotIn("resize", (self.root / "commands").read_text())

    def test_empty(self) -> None:
        """A clean p10 needs a selector but no data transfer or growth."""
        self.empty_p10()
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("g5ext", (self.root / "tmp/overlay/etc/config/fstab").read_text())
        self.assertFalse((self.volume / "upper").exists())
        self.assertNotIn("resize", (self.root / "commands").read_text())

    def test_unrecognized_p10(self) -> None:
        """Reject unknown files, conflicting markers and partial overlays."""
        self.empty_p10()
        for name in (".unknown", "user", "upper", "work", ".g5-stage", ".g5-retired", ".g5-pending"):
            entry = self.volume / name
            entry.mkdir()
            self.assertNotEqual(self.migrate().returncode, 0)
            entry.rmdir()

    def test_resize(self) -> None:
        """Require a matching on-disk token and clear it only after successful growth."""
        self.empty_p10()
        self.write("volume/oem", "keep")
        self.write("volume/.g5-resize", "wrong")
        self.assertIn("Invalid resize marker", self.migrate().stderr)
        self.write("volume/.g5-resize", "11111111-2222-3333-4444-555555555555")
        for failure in ("invalid", "dirty", "early-uncorrected", "failed"):
            self.assertNotEqual(self.migrate(failure).returncode, 0)
            self.assertTrue((self.volume / ".g5-resize").exists())
            self.assertFalse((self.root / "tmp/nbg7815-checked").exists())
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.volume / ".g5-resize").exists())
        self.assertEqual((self.volume / "oem").read_text().strip(), "keep")
        self.assertEqual((self.root / "commands").read_text().count("resize"), 2)

    def test_cleanup_guards(self) -> None:
        """Refuse nested mounts, a mismatched UUID, failsafe and a pending migration."""
        self.merged_layout()
        self.assertEqual(self.migrate().returncode, 0)
        self.assertNotEqual(self.migrate().returncode, 0)
        (self.volume / ".g5-pending").unlink()
        (self.volume / "upper").mkdir()
        (self.volume / "work").mkdir()
        self.write("proc/self/mountinfo", "7 1 8:0 / ./volume/.g5-retired/upper/data rw")
        self.assertNotEqual(self.finalize(), 0)
        self.write("proc/self/mountinfo", "1 2 7:0 /")
        self.write("tmp/.failsafe", "")
        self.assertNotEqual(self.finalize(), 0)
        (self.root / "tmp/.failsafe").unlink()
        self.write("volume/.g5-retired/ready", "wrong")
        self.assertNotEqual(self.finalize(), 0)
        self.assertTrue((self.volume / ".g5-retired/upper").is_dir())
