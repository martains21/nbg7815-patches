"""Simulate extroot operations entirely inside a disposable directory."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class StorageTest(unittest.TestCase):
    def test_migration(self) -> None:
        """Only explicit enable on an empty, idle volume may commit fstab."""
        source = Path("modules/storage/usr/sbin/nbg7815-extroot").read_text()
        source = source.replace("[ -b ", "[ -f ")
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
rsync() { echo copied >> commands; }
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
