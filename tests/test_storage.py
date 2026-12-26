"""Simulate extroot operations entirely inside a disposable directory."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class StorageTest(unittest.TestCase):
    def test_migration(self) -> None:
        """Only explicit enable on an empty, idle volume may commit fstab."""
        source = Path("modules/storage/usr/sbin/nbg7815-extroot").read_text()
        source = source.replace("[ -b ", "[ -f ").replace(". /lib/functions.sh", ". ./functions")
        for prefix in ("tmp/sysinfo", "sys/", "proc/", "overlay/", "dev/mmc"):
            source = source.replace("/" + prefix, "./" + prefix)
        mock = """
blkid() {
    case "$3" in
        TYPE) echo ext4 ;;
        LABEL) echo G5-OVERLAY ;;
        UUID) echo "$expected" ;;
        *) echo "$dev" ;;
    esac
}
uci() { echo "$*" >> commands; [ "$*" != "-q get fstab.g5ext" ]; }
mount() {
    echo "$*" >> mounts
    if [ "$scenario" = occupied ]; then touch "$tmp/.data"; fi
}
umount() { :; }
mktemp() { mkdir volume && echo volume; }
rmdir() { :; }
rsync() { mkdir "$4"; echo copied >> commands; }
sync() { :; }
expected=11111111-2222-3333-4444-555555555555
scenario=$4
set -- "$1" "$2" "$3"
"""
        for scenario in ("check", "mounted", "occupied", "wrong", "enable"):
            with self.subTest(scenario=scenario), TemporaryDirectory() as temp:
                root = Path(temp)
                for name, value in (
                    ("tmp/sysinfo/board_name", "zyxel,nbg7815"),
                    ("functions", "config_load() { :; }; config_foreach() { :; }"),
                    ("sys/block/mmcblk0/device/type", "MMC"),
                    ("sys/class/block/mmcblk0p10/dev", "179:10"),
                    ("dev/mmcblk0p10", ""), ("proc/mounts", "loop /overlay ext4 rw"),
                    ("proc/self/mountinfo", "1 2 179:10 /" if scenario == "mounted" else ""),
                ):
                    file = root / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(value + "\n")
                (root / "overlay/upper").mkdir(parents=True)
                (root / "commands").touch()
                uuid = "11111111-2222-3333-4444-555555555555"
                action = "check" if scenario == "check" else "enable"
                result = subprocess.run(["sh", "-c", mock + source, "test", action,
                                         "./dev/mmcblk0p10", uuid[::-1] if scenario == "wrong" else uuid,
                                         scenario], cwd=root, capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, scenario in ("check", "enable"), result.stderr)
                commands = (root / "commands").read_text()
                self.assertEqual("commit fstab" in commands, scenario == "enable")
                self.assertEqual("copied" in commands, scenario == "enable")
                if scenario == "check":
                    self.assertIn("ro,noload", (root / "mounts").read_text())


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
            ("tmp/nbg7815-storage-firstboot", ""),
            ("sys/block/mmcblk0/device/type", "MMC"),
            ("sys/block/mmcblk0/queue/logical_block_size", "512"),
            ("sys/block/loop0/loop/backing_file", "/dev/mmcblk0p4"),
            ("sys/class/block/mmcblk0p11/dev", "179:11"),
            ("proc/mounts", "/dev/loop0 /overlay f2fs rw,noatime 0 0"),
            ("proc/self/mountinfo", "1 2 7:0 /"),
            ("dev/mmcblk0p11", ""),
            ("overlay/upper/settings", "initial"),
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
        source = source.replace("[ -b ", "[ -f ").replace(". /lib/functions.sh", ". ./functions")
        for prefix in ("tmp/", "sys/", "proc/", "overlay/", "dev/mmc"):
            source = source.replace(" /" + prefix, " ./" + prefix).replace('"/' + prefix, '"./' + prefix)
        source = source.replace("dev=/dev/mmc", "dev=./dev/mmc")
        self.write("functions", """
config_load() { :; }
config_foreach() { "$1" section; }
config_get_bool() { enabled=0; if [ "$scenario" = enabled ] || [ "$scenario" = legacy ]; then enabled=1; fi; }
config_get() {
    target=/overlay; device=; id=; label=; fstype=ext4
    if [ "$scenario" = legacy ]; then device=$dev; fi
}
""")
        mock = """
scenario=$1
real_rsync=${G5_TEST_LINUX:-0}
set -- auto
blkid() {
    case "$3" in
        TYPE) echo ext4 ;;
        LABEL) echo overlay ;;
        UUID) echo 11111111-2222-3333-4444-555555555555 ;;
        *) echo "$dev" ;;
    esac
}
uci() { echo "$*" >> commands; [ "$*" != "-q get fstab.g5ext" ]; }
e2fsck() {
    if [ "$1" = -fp ]; then
        echo precheck >> commands
        [ "$scenario" != uncorrected ] || return 4
    fi
    [ "$scenario" != dirty ]
}
resize2fs() { echo resize >> commands; }
mount() { echo "$*" >> commands; }
umount() { :; }
mktemp() { if [ "$#" = 1 ]; then echo volume; else command mktemp "$@"; fi; }
rmdir() { if [ "$1" != volume ]; then command rmdir "$1"; fi; }
rsync() {
    [ "$scenario" != full ] || return 1
    if [ "$real_rsync" = 1 ]; then
        command rsync "$@"
    else
        cp -R ./overlay/upper "$4"
    fi
}
sync() { :; }
"""
        shell = ["busybox", "ash"] if os.getenv("G5_TEST_LINUX") == "1" else ["sh"]
        return subprocess.run([*shell, "-c", mock + source, "test", scenario],
                              cwd=self.root, capture_output=True, text=True)

    def managed_p11(self) -> None:
        """Simulate the previous auto-extroot layout, which must never be merged."""
        self.write("volume/.g5-owner", "nbg7815-v1 11111111-2222-3333-4444-555555555555")
        (self.volume / "upper").mkdir()
        (self.volume / "work").mkdir()

    def finalize(self, scenario: str = "normal", partition: int = 11) -> int:
        """Run the actual cleanup against the temporary volume only."""
        service = Path("modules/storage/etc/init.d/nbg7815-finalize").read_text()
        service = service.replace("/overlay", "./volume").replace("/proc/", "./proc/").replace("/tmp/", "./tmp/")
        self.write("proc/mounts", f"/dev/mmcblk0p{partition} ./volume ext4 rw,noatime 0 0\n"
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

    def test_upgrade(self) -> None:
        """Keep OEM data and old files isolated while restoring the new system's settings."""
        self.managed_p11()
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("commit fstab", (self.root / "commands").read_text())
        self.write("volume/upper/old-package", "legacy")
        self.write("proc/mounts", "/dev/mmcblk0p11 /overlay ext4 rw,noatime 0 0")
        self.assertNotEqual(self.migrate().returncode, 0)
        self.assertTrue((self.volume / ".g5-retired/ready").is_file())
        self.assertEqual(self.finalize(), 0)
        self.assertFalse((self.volume / ".g5-retired").exists())
        self.write("proc/mounts", "/dev/loop0 /overlay f2fs rw,noatime 0 0")
        self.write("overlay/upper/settings", "restored")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.volume / "upper/settings").read_text(), "restored\n")
        self.assertFalse((self.volume / "upper/old-package").exists())
        old = self.volume / ".g5-retired/upper/old-package"
        self.assertTrue(old.exists())
        self.assertNotEqual(self.finalize("failed"), 0)
        self.assertTrue(old.exists())
        self.write("volume/g5-data/user-file", "preserve")
        self.write("volume/.g5-previous.legacy/upper/data", "preserve")
        self.assertEqual(self.finalize(), 0)
        self.assertFalse(old.exists())
        self.assertTrue((self.volume / "g5-data/user-file").is_file())
        self.assertTrue((self.volume / ".g5-previous.legacy/upper/data").is_file())
        self.assertTrue((self.volume / "upper/settings").is_file())
        self.assertEqual((self.volume / "oem").read_text(), "keep")

    def test_refusals(self) -> None:
        """Reject conflicts and incomplete copies before changing any boot setting."""
        self.managed_p11()
        for case in ("enabled", "dirty", "full"):
            with self.subTest(case=case):
                self.assertNotEqual(self.migrate(case).returncode, 0)
        self.assertTrue((self.volume / ".g5-stage").exists())
        self.assertNotEqual(self.migrate().returncode, 0)
        self.assertNotIn("set fstab", (self.root / "commands").read_text())

    def test_unknown_layout(self) -> None:
        """An off-by-one sector difference must prevent even the test mount."""
        self.write("sys/block/mmcblk0/mmcblk0p11/start", "1355811")
        result = self.migrate()
        self.assertIn("Unexpected p11 geometry", result.stderr)
        self.assertEqual((self.root / "commands").read_text().strip(), "")

    def test_boot_gate(self) -> None:
        """Only a successful one-shot migration may request a reboot, never failsafe."""
        service = Path("modules/storage/etc/init.d/nbg7815-storage").read_text()
        service = service.replace("/tmp/", "./tmp/").replace("/etc/uci-defaults/", "./")
        service = service.replace("/usr/sbin/nbg7815-extroot auto", 'return_code "$1"')
        late = Path("modules/storage/etc/init.d/nbg7815-finalize").read_text()
        service += """
return_code() { return "$1"; }
logger() { :; }
board_name() { echo zyxel,nbg7815; }
sync() { :; }
reboot() { echo reboot; }
boot 1
touch 99_nbg7815_storage
boot 0
mv 99_nbg7815_storage tmp/.failsafe
boot 0
mv tmp/.failsafe inactive
[ ! -e tmp/nbg7815-storage-reboot ] || exit 10
boot 0
[ -f tmp/nbg7815-storage-reboot ] || exit 11
"""
        service += late.replace("/tmp/", "./tmp/").replace("/overlay", "./overlay")
        service += """
boot
boot
"""
        for state in (None, "1", "2"):
            with self.subTest(state=state):
                marker = self.root / "overlay/.fs_state"
                marker.unlink(missing_ok=True)
                if state:
                    marker.symlink_to(state)
                result = subprocess.run(["sh", "-c", service], cwd=self.root, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "reboot\n" if state == "2" else "", result.stderr)
                self.assertFalse((self.root / "tmp/nbg7815-storage-reboot").exists())

    def test_legacy_upper(self) -> None:
        """Remove only extroot markers, preserving unrelated files exactly."""
        self.empty_p10()
        for name in (".extroot-default", ".extroot-uuid", "dropbear"):
            self.write("overlay/upper/etc/" + name, "old")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        etc = self.volume / "upper/etc"
        self.assertEqual((etc / "dropbear").read_text(), "old\n")
        self.assertFalse(list(etc.glob(".extroot-*")))
        self.assertTrue((self.root / "overlay/upper/etc/dropbear").is_file())

    def test_active_p10(self) -> None:
        """A running p10 must never enter migration or request another reboot."""
        self.merged_layout()
        self.write("proc/mounts", "/dev/mmcblk0p10 /overlay ext4 rw,noatime 0 0")
        result = self.migrate("legacy")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected standard writable OpenWrt loop overlay", result.stderr)
        self.assertEqual((self.root / "commands").read_text().strip(), "")
        self.assertTrue((self.volume / "upper/old").exists())

    def test_no_dropbear_directory(self) -> None:
        """Leave service directory creation to the installed firmware."""
        self.empty_p10()
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.volume / "upper/etc/dropbear").exists())

    def test_keep_dropbear_keys(self) -> None:
        """An existing restored key directory must survive the handover."""
        self.merged_layout()
        self.write("overlay/upper/etc/dropbear/host_key", "preserved")
        result = self.migrate("legacy")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.volume / "upper/etc/dropbear/host_key").read_text().strip(), "preserved")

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

    def test_clean_and_two_updates(self) -> None:
        """Bootstrap p10 once, then rotate twice without resizing or losing data."""
        self.empty_p10()
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.volume / ".g5-retired").exists())
        self.assertTrue((self.volume / "work").is_dir())
        self.write("volume/g5-data/file", "keep")
        for version in ("second", "third"):
            self.write("proc/mounts", "/dev/loop0 /overlay ext4 rw,noatime 0 0")
            self.write("overlay/upper/settings", version)
            result = self.migrate()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((self.volume / ".g5-retired/ready").is_file())
            self.assertEqual(self.finalize(partition=10), 0)
            self.assertFalse((self.volume / ".g5-retired").exists())
            self.assertEqual((self.volume / "upper/settings").read_text().strip(), version)
            self.assertEqual((self.volume / "g5-data/file").read_text().strip(), "keep")
        self.assertNotRegex((self.root / "commands").read_text(), "resize|precheck")

    def test_unrecognized_p10(self) -> None:
        """Reject unknown files, incomplete migrations and half-created overlays."""
        self.empty_p10()
        for name in (".unknown", "user", "upper", "work", ".g5-stage"):
            entry = self.volume / name
            entry.mkdir()
            self.assertNotEqual(self.migrate().returncode, 0)
            entry.rmdir()
        self.write("overlay/.g5-resize", "11111111-2222-3333-4444-555555555555")
        self.assertNotEqual(self.migrate().returncode, 0)
        self.assertNotIn("commit fstab", (self.root / "commands").read_text())

    def test_resize_check_failure(self) -> None:
        """Keep the recovery marker when the forced check fails."""
        self.merged_layout()
        self.write("overlay/.g5-resize", "11111111-2222-3333-4444-555555555555")
        self.assertNotEqual(self.migrate("uncorrected").returncode, 0)
        self.assertTrue((self.root / "overlay/.g5-resize").exists())
        self.assertNotIn("resize", (self.root / "commands").read_text())

    def test_resume(self) -> None:
        """Only resize after reboot into the expected GPT and filesystem UUID."""
        self.merged_layout()
        (self.root / "tmp/nbg7815-storage-firstboot").unlink()
        self.write("overlay/.g5-resize", "wrong")
        self.assertNotEqual(self.migrate().returncode, 0)
        self.write("overlay/.g5-resize", "11111111-2222-3333-4444-555555555555")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / "overlay/.g5-resize").exists())
        self.assertEqual((self.root / "commands").read_text().count("resize"), 1)

    def test_merged_overlay(self) -> None:
        """Adopt legacy p10 once, retaining the old upper and disabling its duplicate mount."""
        self.merged_layout()
        result = self.migrate("legacy")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = (self.root / "commands").read_text()
        self.assertEqual(commands.count("fstab.@mount[0].enabled=0"), 2)
        self.assertNotIn("resize", commands)
        self.assertIn("mmcblk0p10", commands)
        self.assertIn("commit fstab", commands)
        self.assertTrue((self.volume / ".g5-retired/upper/old").is_file())
        self.assertEqual((self.volume / "upper/settings").read_text(), "initial\n")

    def test_cleanup_guards(self) -> None:
        """Refuse nested mounts, a mismatched UUID, failsafe and a pending migration."""
        self.managed_p11()
        self.assertEqual(self.migrate().returncode, 0)
        self.assertNotEqual(self.migrate().returncode, 0)
        self.write("proc/self/mountinfo", "7 1 8:0 / ./volume/.g5-retired/upper/data rw")
        self.assertNotEqual(self.finalize(), 0)
        self.write("proc/self/mountinfo", "1 2 7:0 /")
        self.write("tmp/.failsafe", "")
        self.assertNotEqual(self.finalize(), 0)
        (self.root / "tmp/.failsafe").unlink()
        self.write("volume/.g5-retired/ready", "wrong")
        self.assertNotEqual(self.finalize(), 0)
        self.assertTrue((self.volume / ".g5-retired/upper").is_dir())
