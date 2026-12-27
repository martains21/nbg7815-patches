"""Exercise the firmware's partition planner against disposable regular files."""

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

LIBRARY = Path("modules/storage/lib/nbg7815-merge.sh")


class PartitionTest(unittest.TestCase):
    def setUp(self) -> None:
        """Build mock sysfs for the original 11-partition layout."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.disk = self.root / "mmcblk0"
        self.lib = LIBRARY.read_text().replace("/sys/class/block/", "./")
        self.table = "label: gpt\nfirst-lba: 34\n"
        start = 34
        for index, size in enumerate((16384, 2048, 12288, 122880, 8192, 2048, 12288,
                                      122880, 8192, 1048576, 5767168), 1):
            part = self.root / f"mmcblk0p{index}"
            part.mkdir()
            (part / "start").write_text(str(start))
            (part / "size").write_text(str(size))
            self.table += f'{part} : start={start:12}, size={size:12}, type=L, name="slot{index}"\n'
            start += size

    def plan(self, table: str) -> subprocess.CompletedProcess:
        """Invoke the shell planner with no real device access."""
        script = self.lib + '\nfail() { exit 1; }\ng5_plan_gpt "$1"'
        return subprocess.run(["sh", "-ec", script, "planner", self.disk], input=table,
                              text=True, cwd=self.root, capture_output=True)

    def test_geometry(self) -> None:
        """Reject truncated, inconsistent and extra partition tables."""
        result = self.plan(self.table)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("7098301", result.stdout)
        self.assertNotIn("mmcblk0p11", result.stdout)
        self.assertNotEqual(self.plan(self.table.replace("307234", "307235")).returncode, 0)
        self.assertNotEqual(self.plan(self.table.split("mmcblk0p11")[0]).returncode, 0)
        self.assertNotEqual(self.plan(self.table + f"{self.disk}p12 : start=1\n").returncode, 0)

    @unittest.skipUnless(shutil.which("sfdisk"), "Linux sfdisk required")
    def test_disk_image(self) -> None:
        """Round-trip GPT using the production writer on a sparse 3.53 GiB file."""
        with self.disk.open("wb") as file:
            file.truncate(7405568 * 512)
        subprocess.run(["sfdisk", self.disk], input=self.table, text=True, check=True,
                       stdout=subprocess.DEVNULL)
        before = json.loads(subprocess.check_output(["sfdisk", "--json", self.disk]))["partitiontable"]
        dump = subprocess.check_output(["sfdisk", "--dump", self.disk], text=True)
        result = self.plan(dump)
        self.assertEqual(result.returncode, 0, result.stderr)
        for option in ("--no-act", ""):
            subprocess.run(["sh", "-ec", self.lib + f'\ng5_write_gpt {option} "$1"', "test", self.disk],
                           input=result.stdout, text=True, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["sfdisk", "--verify", self.disk], check=True, stdout=subprocess.DEVNULL)
        after = json.loads(subprocess.check_output(["sfdisk", "--json", self.disk]))["partitiontable"]
        before["partitions"].pop()
        before["partitions"][-1]["size"] = 7098301
        self.assertEqual(before, after)

    @unittest.skipUnless(shutil.which("sfdisk"), "Linux tools required")
    def test_factory(self) -> None:
        """Run the entire first stage with file-backed GPT and simulated mount points."""
        with self.disk.open("wb") as file:
            file.truncate(7405568 * 512)
        subprocess.run(["sfdisk", self.disk], input=self.table, text=True, check=True,
                       stdout=subprocess.DEVNULL)
        (self.root / "volume").mkdir()
        (self.root / "volume/oem").write_text("factory")
        (self.root / "overlay").mkdir()
        (self.root / "size").write_text("7405568")
        lib = self.lib.replace("/dev/mmcblk0", str(self.disk)).replace("/sys/block/mmcblk0/size", "size")
        lib = lib.replace("/overlay/.g5-resize", "overlay/.g5-resize")
        script = lib + """
fail() { echo "$*" >&2; exit 1; }
g5_check_idle() { :; }
check_target() { :; }
check_layout() { :; }
dev=/dev/mmcblk0p11
blkid() { echo p10-id; }
e2fsck() { :; }
tune2fs() { :; }
mount() { :; }
umount() { :; }
sync() { :; }
mktemp() { mkdir plan && echo plan; }
tmp=volume
uuid=p11-id
g5_merge_factory
"""
        result = subprocess.run(["sh", "-eu", "-c", script], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({p.name for p in (self.root / "plan/p10").iterdir()}, {"upper", "work"})
        self.assertEqual(list((self.root / "plan").iterdir()), [self.root / "plan/p10"])
        self.assertIn("without a backup", result.stderr)
        self.assertEqual((self.root / "overlay/.g5-resize").read_text(), "p10-id\n")
        table = json.loads(subprocess.check_output(["sfdisk", "--json", self.disk]))["partitiontable"]
        self.assertEqual(len(table["partitions"]), 10)
        self.assertEqual(table["partitions"][-1]["size"], 7098301)
