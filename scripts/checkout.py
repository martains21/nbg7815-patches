"""Check out a stable OpenWrt tag into a new openwrt directory."""

import json
import os
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen


def stable_tag(version: str) -> str:
    """Resolve latest or a numbered release. Reject branch names and release candidates."""
    if version == "latest":
        with urlopen("https://downloads.openwrt.org/.versions.json", timeout=30) as response:
            version = json.load(response)["stable_version"]
    if not re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]+", version):
        raise ValueError("VERSION must be latest or a stable release such as 25.12.7")
    return f"v{version}"


if __name__ == "__main__":
    tag = stable_tag(os.environ.get("VERSION", "latest"))
    if Path("openwrt").exists():
        raise SystemExit("openwrt already exists. Use a fresh workspace for baseline builds.")
    print(f"Building OpenWrt {tag}", flush=True)
    subprocess.run(["git", "clone", "--depth=1", "--branch", tag,
                    "https://github.com/openwrt/openwrt.git", "openwrt"], check=True)
