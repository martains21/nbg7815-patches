#!/bin/sh
# Only create a new disposable image in an empty working directory.
set -eu
mkdir g5-image
cd g5-image
truncate -s "$((7405568 * 512))" emmc.img
sfdisk emmc.img <<'GPT'
label: gpt
first-lba: 34
start=34,size=16384,name="rootfs_data"
start=16418,size=2048,name="header"
start=18466,size=12288,name="0:HLOS"
start=30754,size=122880,name="rootfs"
start=153634,size=8192,name="0:WIFIFW"
start=161826,size=2048,name="header_1"
start=163874,size=12288,name="0:HLOS_1"
start=176162,size=122880,name="rootfs_1"
start=299042,size=8192,name="0:WIFIFW_1"
start=307234,size=1048576,name="nbg"
start=1355810,size=5767168,name="appdata"
GPT
mkdir contents
echo retained >contents/oem
mkfs.ext4 -q -F -b 4096 -L backup -E offset=$((34*512)) emmc.img 2048
mkfs.ext4 -q -F -b 4096 -L nbg -E offset=$((307234*512)) -d contents emmc.img 131072
mkfs.ext4 -q -F -b 4096 -L appdata -E offset=$((1355810*512)) emmc.img 720896
