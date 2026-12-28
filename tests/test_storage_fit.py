"""Verify the boot argument in the embedded device tree, not the source alone."""
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from scripts.artifacts import check_fit


@unittest.skipUnless(shutil.which("dtc") and shutil.which("fdtget"), "device-tree-compiler required")
class StorageFitTest(unittest.TestCase):
    def test_selected_tree(self) -> None:
        """Reject a wrong parameter even when kernel data contains the right string."""
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            image = work / "sysupgrade.bin"
            for value, compression in ((1, "gzip"), (0, "gzip"), (1, "lzma")):
                tree = '/dts-v1/; / { chosen { bootargs-append = " fstools_ignore_partname=%d"; }; };' % value
                fit = """/dts-v1/; / {
                    configurations { config@nbg7815 { kernel = "kernel-1"; fdt = "fdt-1"; }; };
                    images { fdt-1 { data = /incbin/("board.dtb"); };
                             kernel-1 { compression = "%s"; data = "fstools_ignore_partname=1"; }; }; };""" % compression
                for source, output in ((tree, "board.dtb"), (fit, "kernel")):
                    subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", output],
                                   cwd=work, text=True, input=source, check=True)
                with tarfile.open(image, "w") as archive:
                    archive.add(work / "kernel", "sysupgrade-zyxel_nbg7815/kernel")
                if compression == "lzma":
                    for storage in (True, False):
                        with self.assertRaisesRegex(ValueError, "Expected gzip"):
                            check_fit(image, storage=storage)
                elif value:
                    check_fit(image, storage=True)
                else:
                    with self.assertRaisesRegex(ValueError, "rootdisk option"):
                        check_fit(image, storage=True)
