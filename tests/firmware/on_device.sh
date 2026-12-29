#!/bin/sh
# Read-only acceptance checks for the default NBG7815 profile after boot.
# Pass the storage profile explicitly so a missing module cannot silently pass.
case "${1:-}" in layout-b|auto-extroot|standard) ;; *) echo "Expected layout-b, auto-extroot or standard"; exit 2 ;; esac
[ "$(cat /tmp/sysinfo/board_name)" = zyxel,nbg7815 ] || { echo 'Wrong board'; exit 2; }
failures=0
check() {
	local label="$1"
	shift
	if "$@" >/dev/null 2>&1; then
		echo "PASS $label"
	else
		echo "FAIL $label"
		failures=$((failures + 1))
	fi
}

# Monotonic seconds from the same clock as fanctld.
cooling_live() {
	local sampled state profile reason rest now
	read -r sampled state profile reason rest < /tmp/nbg7815-cooling || return 1
	read -r now rest < /proc/uptime || return 1
	now=${now%%.*}
	case "$sampled" in ''|*[!0-9]*) return 1 ;; esac
	[ "$sampled" -le "$now" ] && [ "$((now - sampled))" -le 15 ] || return 1
	[ ! -e /tmp/nbg7815-fan-error ] && [ "$state" = "$(fanctl status)" ] || return 1
	case "$reason" in fault|invalid|emergency|'') return 1 ;; esac
}

# Verify filesystem capacity too. A larger GPT entry alone does not grow ext4.
expanded_ext4() {
	local details
	details=$(tune2fs -l /dev/mmcblk0p10) || return 1
	printf '%s\n' "$details" | awk '/^Block count:/ {n=$3} /^Block size:/ {s=$3} END {exit !(n*s >= 7098301*512-4095 && n*s <= 7098301*512)}'
}

manual_bluetooth() {
	local file
	[ -x /etc/init.d/nbg7815-bluetooth ] || return 1
	for file in /etc/rc.d/S*nbg7815-bluetooth; do
		[ ! -e "$file" ] && [ ! -L "$file" ] || return 1
	done
}

# Confirm the GPIO driver and sysfs objects without changing the displayed color.
rgb_controls_present() {
	local count=0 file
	for file in /sys/class/leds/nbg7815:led*/multi_intensity; do
		if [ -r "$file" ]; then count=$((count + 1)); fi
	done
	[ "$count" = 9 ]
}

check 'ubus responds' ubus call system board
check 'root is writable OverlayFS' grep -q ' / overlay rw,.*,upperdir=/overlay/upper,' /proc/mounts
if [ "$1" = layout-b ]; then
	check 'B partition map' sh -c '. /lib/g5-layout.sh && g5_matches /etc/g5-partitions'
	check 'B compatibility' test "$(uci -q get 'system.@system[0].compat_version')" = 2.0
	check 'root disk lookup' grep -qw fstools_partname_fallback_scan=1 /proc/cmdline
	check 'p10 mounted on /overlay' grep -q '^/dev/mmcblk0p10 /overlay f2fs rw,' /proc/mounts
	check 'no Extroot service' test ! -e /usr/sbin/nbg7815-extroot
elif [ "$1" = auto-extroot ]; then
	check 'p1 excluded from fstools lookup' grep -qw fstools_ignore_partname=1 /proc/cmdline
	check 'p10 mounted on /overlay' grep -q '^/dev/mmcblk0p10 /overlay ext4 rw,' /proc/mounts
	check 'p10 start' grep -qx 307234 /sys/block/mmcblk0/mmcblk0p10/start
	check 'p10 length' grep -qx 7098301 /sys/block/mmcblk0/mmcblk0p10/size
	check 'ext4 fills p10' expanded_ext4
	check 'no p11' test ! -e /sys/block/mmcblk0/mmcblk0p11
	for entry in .g5-resize .g5-pending .g5-retired; do
		check "cleared $entry" test ! -e "/overlay/$entry"
	done
else
	check 'no merge helper' test ! -e /lib/nbg7815-direct
fi
check 'fan sensor snapshot fresh and consistent with GPIO' cooling_live
check 'LuCI hardware view installed' test -s /www/luci-static/resources/view/system/nbg7815.js
check 'nine RGB controls' rgb_controls_present
check 'Bluetooth manual startup' manual_bluetooth
check '800 MHz OPP available' grep -qw 800000 /sys/devices/system/cpu/cpufreq/policy0/scaling_available_frequencies
if [ -x /usr/bin/nbg7815-diag ]; then
	/usr/bin/nbg7815-diag || failures=$((failures + 1))
else
	echo 'FAIL missing diagnostics'
	failures=$((failures + 1))
fi
echo "Failed checks: $failures"
[ "$failures" = 0 ]
