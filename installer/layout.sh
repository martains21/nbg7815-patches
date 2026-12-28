# SPDX-License-Identifier: GPL-2.0-only
# Match the entire device before allowing an installation or upgrade.
g5_matches() {
	local n start size name path last
	[ "$(cat /sys/block/mmcblk0/size)" = 7405568 ] || return 1
	[ "$(cat /sys/block/mmcblk0/queue/logical_block_size)" = 512 ] || return 1
	while read -r n start size name; do
		last="$n"
		path="/sys/block/mmcblk0/mmcblk0p$n"
		[ "$(cat "$path/start")" = "$start" ] &&
		[ "$(cat "$path/size")" = "$size" ] &&
		grep -Fxq "PARTNAME=$name" "$path/uevent" || return 1
	done < "$1"
	set -- /sys/block/mmcblk0/mmcblk0p[0-9]*
	[ "$last" = "$#" ]
}
