# SPDX-License-Identifier: GPL-2.0-only
# This library lives only in the installer RAM filesystem.
. /lib/upgrade/common.sh
. /lib/upgrade/emmc.sh
. /lib/g5-layout.sh

g5_detect() {
	sfdisk --verify /dev/mmcblk0 || return 1
	if g5_matches /etc/g5-partitions; then
		mode=existing
	elif g5_matches /factory; then
		mode=factory
	else
		echo "Unsupported GPT. No changes made."
		return 1
	fi
}

g5_partition() {
	local n
	[ "$mode" = factory ] || return 0
	for n in 2 5 6 9; do
		dd if="/dev/mmcblk0p$n" of="/tmp/part$n" bs=65536
		cmp "/tmp/part$n" "/dev/mmcblk0p$n"
	done
	sfdisk --wipe never --wipe-partitions never /dev/mmcblk0 </layout.gpt
	sync
	sfdisk --verify /dev/mmcblk0
	g5_matches /etc/g5-partitions
	for n in 2 5 6 9; do
		dd if="/tmp/part$n" of="/dev/mmcblk0p$n" bs=65536
		cmp "/tmp/part$n" "/dev/mmcblk0p$n"
	done
	sync
}

g5_write_slot() {
	local dest="$1" name device
	g5_matches /etc/g5-partitions
	case "$dest" in 4|8) ;; *) return 1 ;; esac
	EMMC_KERN_DEV="/dev/mmcblk0p$((dest - 1))"
	EMMC_ROOT_DEV="/dev/mmcblk0p$dest"
	EMMC_DATA_DEV=/dev/mmcblk0p1
	emmc_do_upgrade /sysupgrade.tar
	if [ -n "$UPGRADE_BACKUP" ]; then
		emmc_copy_config
	fi
	sync
	# emmc.sh counts dd records but does not check all pipeline failures.
	for name in kernel root; do
		device="$EMMC_ROOT_DEV"
		[ "$name" != kernel ] || device="$EMMC_KERN_DEV"
		tar -xOf /sysupgrade.tar "sysupgrade-zyxel_nbg7815/$name" > /tmp/expected
		[ -s /tmp/expected ]
		head -c "$(wc -c </tmp/expected)" "$device" | cmp - /tmp/expected
	done
	echo "INSTALL wrote $dest"
}
