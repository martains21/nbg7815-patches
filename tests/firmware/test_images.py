"""Generate disposable firmware-shaped fixtures. Never run router code."""

import hashlib
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest

from images import FIT, MIB, check_files, check_size, image_paths, verify


class ImageTest(unittest.TestCase):
    def test_board_permissions(self) -> None:
        """A missing execute bit must fail even when the expected file exists."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            helper = root / "files/usr/bin/nbg7815-bt-pskey"
            helper.parent.mkdir(parents=True)
            helper.touch()
            for mode in (0o644, 0o755):
                helper.chmod(mode)
                image = root / str(mode)
                subprocess.run(["mksquashfs", root / "files", image, "-no-xattrs"],
                               check=True, stdout=subprocess.DEVNULL)
                if mode == 0o644:
                    with self.assertRaisesRegex(ValueError, "nbg7815-bt-pskey"):
                        image_paths(image)
                else:
                    self.assertIn("usr/bin/nbg7815-bt-pskey", image_paths(image))

    def test_sizes(self) -> None:
        """Reject overflow and unaligned images at the physical boundaries."""
        check_size(6 * MIB, 59 * MIB)
        for kernel, root in ((6 * MIB + 1, MIB), (MIB, 60 * MIB), (MIB, MIB + 1)):
            with self.assertRaises(ValueError):
                check_size(kernel, root)

    def test_manual_bluetooth(self) -> None:
        """Keep the service available without launching it during boot."""
        paths = {"etc/init.d/nbg7815-bluetooth"}
        check_files(paths, {"bluetooth"}, False)
        paths.add("etc/rc.d/S96nbg7815-bluetooth")
        with self.assertRaisesRegex(ValueError, "Bluetooth autostart"):
            check_files(paths, {"bluetooth"}, False)
        check_files(paths, {"bluetooth"}, False, manual_bt=False)

    def test_bluetooth_management(self) -> None:
        """Reject an incomplete BlueZ management stack."""
        paths = {"etc/init.d/nbg7815-bluetooth", "usr/bin/bluetoothctl",
                 "usr/bin/bluetoothd", "usr/bin/hciattach", "usr/bin/nbg7815-bt-pskey",
                 "usr/libexec/nbg7815-bt"}
        check_files(paths, {"bluetooth"}, False, bluez=True)
        for path in paths:
            with self.assertRaises(ValueError):
                check_files(paths - {path}, {"bluetooth"}, False, bluez=True)

    def test_variant(self) -> None:
        """Missing startup links and unexpected privileged hooks must fail."""
        for paths, modules in (({"lib/nbg7815-merge.sh"}, set()),
                               ({"etc/init.d/nbg7815-storage"}, {"extended_storage"}),
                               ({"lib/preinit/81_nbg7815_wifi"}, set())):
            with self.assertRaises(ValueError):
                check_files(paths, modules, True)

    def test_performance(self) -> None:
        """Check tuning services, tools and boot markers independently."""
        paths = {"etc/init.d/nbg7815-adaptive", "etc/rc.d/S94nbg7815-adaptive",
                 "usr/libexec/platform/nbg7815-adaptive.uc", "usr/libexec/platform/packet-steering.sh",
                 "usr/sbin/ethtool", "lib/preinit/82_nbg7815_steering", "etc/uci-defaults/98_nbg7815_softflow"}
        modules = {"adaptive", "ethernet_diag", "softflow"}
        check_files(paths, modules, False)
        for path in paths:
            with self.assertRaises(ValueError):
                check_files(paths - {path}, modules, False)

    def test_fan_backends(self) -> None:
        """Require one boot controller and reject fanctld on the PWM image."""
        base = {"etc/config/nbg7815", "etc/init.d/nbg7815", "etc/rc.d/S98nbg7815"}
        gpio = base | {"etc/init.d/fanctld", "etc/rc.d/S95fanctld", "sbin/fanctld",
                       "bin/fanctl", "etc/config/fanctld"}
        check_files(gpio, {"fan"}, False)
        check_files(base, {"fan", "pwm"}, False)
        with self.assertRaises(ValueError):
            check_files(gpio, {"fan", "pwm"}, False)
        with self.assertRaises(ValueError):
            check_files(base, {"fan"}, False)

    def test_images(self) -> None:
        """Validate actual SquashFS and tar handling on both variants and detect corruption."""
        for storage in (True, False):
            with self.subTest(storage=storage), TemporaryDirectory() as temp:
                root = Path(temp)
                variant = "auto-extroot" if storage else "standard"
                directory = root / f"fixture-{variant}-wifi-off"
                directory.mkdir()
                source = root / "files"
                source.mkdir()
                (source / "etc").mkdir()
                (source / "etc/openwrt_release").touch()
                if storage:
                    for name in ("lib/nbg7815-direct", "lib/nbg7815-merge.sh",
                                 "lib/preinit/79_nbg7815_guard", "lib/preinit/81_nbg7815_confirm",
                                 "usr/sbin/nbg7815-extroot",
                                 "sbin/block", "usr/sbin/blkid", "usr/sbin/e2fsck",
                                 "usr/sbin/sfdisk", "usr/sbin/tune2fs", "usr/sbin/resize2fs"):
                        (source / name).parent.mkdir(parents=True, exist_ok=True)
                        (source / name).touch(mode=0o755)
                    (source / "lib/libfstools.so").write_bytes(b"G5_INSTALL G5_LOOP /lib/nbg7815-direct")
                    (source / "etc/init.d").mkdir(parents=True)
                    (source / "etc/rc.d").mkdir()
                    for priority, name in (("95", "done"), ("99", "nbg7815-finalize")):
                        (source / "etc/init.d" / name).touch(mode=0o755)
                        (source / f"etc/rc.d/S{priority}{name}").symlink_to(f"../init.d/{name}")
                image = root / "root"
                subprocess.run(["mksquashfs", source, image, "-comp", "xz", "-noappend"],
                               check=True, stdout=subprocess.DEVNULL)
                with image.open("ab") as stream:
                    stream.truncate(65536)
                (root / "kernel").write_bytes(FIT)
                (root / "CONTROL").write_text("BOARD=zyxel_nbg7815\n")
                prefix = "example-zyxel_nbg7815-"
                (directory / (prefix + "initramfs-uImage.itb")).write_bytes(FIT)
                (directory / (prefix + "squashfs-factory.bin")).write_bytes(image.read_bytes())
                with tarfile.open(directory / (prefix + "squashfs-sysupgrade.bin"), "w") as archive:
                    for name in ("root", "kernel", "CONTROL"):
                        archive.add(root / name, "sysupgrade-zyxel_nbg7815/" + name)
                report = directory / "modules.txt"
                report.write_text("Modules: region " + ("extended_storage\nDirect Extroot: enabled" if storage else "") +
                                  "\nDependencies: " + ("sfdisk" if storage else "") + "\n. revision\nabc\n")
                sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in directory.iterdir()]
                (directory / "sha256sums").write_text("".join(sums))
                verify(directory, "abc")
                report.write_text("changed")
                with self.assertRaisesRegex(ValueError, "Invalid digest"):
                    verify(directory, "abc")
