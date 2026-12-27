"""Verify the boot argument in the embedded device tree, not the source alone."""
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from scripts.artifacts import check_storage_dtb


@unittest.skipUnless(shutil.which("dtc") and shutil.which("fdtget"), "device-tree-compiler required")
class StorageFitTest(unittest.TestCase):
    def test_selected_tree(self) -> None:
        """Reject a wrong parameter even when kernel data contains the right string."""
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            image = work / "sysupgrade.bin"
            for value in (1, 0):
                tree = '/dts-v1/; / { chosen { bootargs-append = " fstools_ignore_partname=%d"; }; };' % value
                fit = """/dts-v1/; / {
                    configurations { config@nbg7815 { fdt = "fdt-1"; }; };
                    images { fdt-1 { data = /incbin/("board.dtb"); };
                             kernel-1 { data = "fstools_ignore_partname=1"; }; }; };"""
                for source, output in ((tree, "board.dtb"), (fit, "kernel")):
                    subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", output],
                                   cwd=work, text=True, input=source, check=True)
                with tarfile.open(image, "w") as archive:
                    archive.add(work / "kernel", "sysupgrade-zyxel_nbg7815/kernel")
                if value:
                    check_storage_dtb(image)
                else:
                    with self.assertRaisesRegex(ValueError, "rootdisk option"):
                        check_storage_dtb(image)
