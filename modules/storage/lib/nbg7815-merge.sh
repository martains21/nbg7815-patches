# SPDX-License-Identifier: GPL-2.0-only
# Called only with the original p11 mounted read-only and the stock GPT verified.

# Preserve disk/partition GUIDs, attributes, names and the first nine entries.
g5_plan_gpt() {
	local disk="$1" line expected=1 prefix part start size
	while IFS= read -r line; do
		case "$line" in
			"$disk"p*)
				part="${disk}p$expected"
				[ "${line%% *}" = "$part" ] || fail "Unexpected GPT entry"
				prefix=${line#*start=}
				start=${prefix%%,*}
				prefix=${prefix#*size=}
				size=${prefix%%,*}
				[ "$start" -eq "$(cat "/sys/class/block/${part##*/}/start")" ] &&
					[ "$size" -eq "$(cat "/sys/class/block/${part##*/}/size")" ] ||
					fail "GPT and kernel partition map differ"
				expected=$((expected + 1))
				case "$expected" in
					11) line="${line%%size=*}size=     7098301,${prefix#*,}" ;;
					12) continue ;;
					1[3-9]) fail "Extra GPT partition" ;;
				esac
				;;
			/*) fail "Unexpected device in GPT" ;;
		esac
		printf '%s\n' "$line"
	done
	[ "$expected" = 12 ] || fail "Incomplete partition table"
}

g5_write_gpt() {
	sfdisk --no-reread --no-tell-kernel --wipe never --wipe-partitions never "$@"
}

g5_check_idle() {
	local holder swap rest
	for holder in "/sys/class/block/${dev##*/}"/holders/*; do
		[ ! -e "$holder" ] || fail "Partition has a kernel holder"
	done
	while read -r swap rest; do
		[ "$swap" != "$dev" ] || fail "Partition is in use as swap"
	done < /proc/swaps
}

# sfdisk normalizes whitespace when writing the table.
g5_verify_written() {
	local expected actual
	expected=$(tr -d ' ' < "$1")
	actual=$(tr -d ' ' < "$2")
	[ -n "$expected" ] && [ "$expected" = "$actual" ] || fail "GPT readback mismatch"
}

g5_arm_resize() {
	# Persist the one-shot guard before GPT. A stale p11 must never trigger another reboot.
	mount -t ext4 -o nodev,nosuid,noexec "$dev" "$1"
	if [ -e "$1/.g5-resize" ] || [ -L "$1/.g5-resize" ]; then
		umount "$1"
		fail "Already attempted factory merge"
	fi
	( set -C; printf '%s\n' "$uuid" > "$1/.g5-resize" )
	sync
	umount "$1"
}

g5_merge_factory() {
	local disk=/dev/mmcblk0 plan old_uuid="$uuid" source="$dev" path
	[ "$(cat /sys/block/mmcblk0/size)" = 7405568 ] || fail "Unexpected eMMC size"
	g5_check_idle
	dev=/dev/mmcblk0p10
	uuid=$(blkid -p -s UUID -o value "$dev")
	[ -n "$uuid" ] && [ "$uuid" != "$old_uuid" ] || fail "Ambiguous p10 UUID"
	check_target
	g5_check_idle
	e2fsck -fn "$dev" || fail "Invalid p10 filesystem"
	plan=$(mktemp -d /tmp/g5-gpt.XXXXXX)
	mkdir "$plan/p10"
	mount -t ext4 -o ro,noload,nodev,nosuid,noexec "$dev" "$plan/p10"
	for path in upper work etc .g5-resize .g5-pending .g5-retired .g5-owner .g5-factory .g5-stage sysupgrade.tgz; do
		if [ -e "$plan/p10/$path" ] || [ -L "$plan/p10/$path" ]; then
			umount "$plan/p10"
			fail "Reserved path on p10: $path"
		fi
	done
	umount "$plan/p10"
	sfdisk --verify "$disk"
	sfdisk --dump "$disk" > "$plan/before"
	grep -Fxq 'label: gpt' "$plan/before" || fail "Not GPT"
	grep -Fxq 'last-lba: 7405534' "$plan/before" || fail "Unexpected GPT limits"
	g5_plan_gpt "$disk" < "$plan/before" > "$plan/after"
	g5_write_gpt --no-act "$disk" < "$plan/after"
	# The initial noload probe can hide committed journal entries. Replay only
	# after confirming the factory pair, then recheck for an existing overlay before deleting p11.
	umount "$tmp"
	mounted=0
	mount -t ext4 -o ro,nodev,nosuid,noexec "$source" "$tmp"
	mounted=1
	check_layout
	umount "$tmp"
	mounted=0
	echo "WARNING: deleting factory p11 and all its data without a backup" >&2
	g5_arm_resize "$plan/p10"
	tune2fs -L overlay "$dev"
	sync
	sfdisk --dump "$disk" > "$plan/current"
	[ "$(cat "$plan/before")" = "$(cat "$plan/current")" ] || fail "GPT changed during migration"
	# Reboot into the new GPT before growing ext4. The running root uses this disk.
	g5_write_gpt "$disk" < "$plan/after"
	sync
	sfdisk --verify "$disk"
	sfdisk --dump "$disk" > "$plan/written"
	g5_verify_written "$plan/after" "$plan/written"
	sync
	reboot -f
	fail "Reboot returned after GPT change"
}
