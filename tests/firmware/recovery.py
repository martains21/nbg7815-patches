"""Inspect the NBG7815 recovery kernel extracted by dumpimage. Requires Python 3.14."""

from compression import zstd
import gzip
from pathlib import Path
import subprocess
import sys


def ramdisk(kernel: bytes) -> bytes:
    """Find the embedded Zstandard newc archive in the uncompressed ARM64 kernel."""
    offset = 0
    while (offset := kernel.find(b"\x28\xb5\x2f\xfd", offset)) >= 0:
        decoder = zstd.ZstdDecompressor()
        try:
            data = decoder.decompress(kernel[offset:], max_length=128 * 1024**2)
        except zstd.ZstdError:
            offset += 4
            continue
        if decoder.eof and data.startswith(b"070701"):
            return data
        offset += 4
    raise ValueError("Missing or incomplete recovery initramfs")


def check_recovery(kernel: Path) -> None:
    """Check recovery services and storage tools without extracting files to the host."""
    data = ramdisk(gzip.decompress(kernel.read_bytes()))
    listing = subprocess.check_output(["cpio", "-it"], input=data)
    paths = {name.removeprefix("./") for name in listing.decode().splitlines()}
    required = {
        "init", "sbin/sysupgrade", "lib/g5-layout.sh", "etc/g5-partitions",
        "www/cgi-bin/luci", "usr/sbin/uhttpd", "usr/sbin/dropbear", "usr/bin/scp",
        "usr/sbin/dnsmasq", "usr/bin/lsblk", "usr/sbin/sfdisk", "usr/sbin/e2fsck",
        "usr/sbin/fsck.f2fs", "usr/sbin/mkfs.f2fs",
    }
    if missing := required - paths:
        raise ValueError(f"Missing recovery files: {sorted(missing)}")
    if "usr/sbin/nbg7815-extroot" in paths or "etc/install" in paths:
        raise ValueError("Unexpected storage migration code in recovery")
    print("Layout B recovery initramfs contents OK")


if __name__ == "__main__":
    check_recovery(Path(sys.argv[1]))
