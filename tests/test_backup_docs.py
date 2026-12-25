"""Run documented Bash examples against a local SSH fixture, never a router."""

import hashlib
from pathlib import Path
import tarfile
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest


class BackupGuideTest(unittest.TestCase):
    def test_examples(self) -> None:
        """Check streaming, MTD enumeration and refusal of partial eMMC transfers."""
        examples = re.findall(r"```bash\n(.*?)```", Path("docs/backup.ru.md").read_text(), re.S)
        self.assertEqual(len(examples), 4)
        mock = """
ssh() {
    case "$3" in
        'sysupgrade -l') echo etc/config/nbg7815 ;;
        'sysupgrade -k -b -') cat ../source.tar.gz ;;
        *'/sys/block/mmcblk0/size'*) echo 1 ;;
        'cat /dev/mmcblk0') head -c "$bytes" ../source ;;
        'sha256sum /dev/mmcblk0') printf '%s  /dev/mmcblk0\\n' "$digest" ;;
        'cat /proc/mtd') printf 'mtd0: 00000200 00000100 "0:art"\\nmtd1: 00000200 00000100 "0:crt"\\n' ;;
        'cat /dev/mtd0ro'|'cat /dev/mtd1ro') cat ../source ;;
        *) return 1 ;;
    esac
}
"""
        data = bytes(range(256)) * 2
        for size in (512, 511):
            with TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "source").write_bytes(data)
                with tarfile.open(root / "source.tar.gz", "w:gz") as archive:
                    archive.add(root / "source", arcname="source")
                fixture = mock + f"bytes={size}\ndigest={hashlib.sha256(data).hexdigest()}\n"
                for index in (0, 2, 3):
                    result = subprocess.run(["bash", "-c", fixture + examples[index]], cwd=root,
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, index != 2 or size == 512, result.stderr)
                self.assertEqual((root / "emmc-g5/emmc.img").exists(), size == 512)
                self.assertEqual((root / "spi-g5/mtd1.bin").read_bytes(), data)
