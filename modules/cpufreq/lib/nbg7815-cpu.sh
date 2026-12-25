# SPDX-License-Identifier: GPL-2.0-only

# Validate every policy before changing any governor. Leave clock and voltage
# limits under kernel control, including any active thermal constraints.
apply_cpu_policy() {
	local governor policy governors current
	config_get governor cpu governor schedutil
	case "$governor" in
		schedutil|performance) ;;
		*) echo "Expected CPU governor schedutil or performance" >&2; return 1 ;;
	esac

	for policy in /sys/devices/system/cpu/cpufreq/policy[0-9]*; do
		[ -w "$policy/scaling_governor" ] || {
			echo "No writable cpufreq policy at $policy" >&2
			return 1
		}
		read -r governors < "$policy/scaling_available_governors" || return 1
		case " $governors " in
			*" $governor "*) ;;
			*) echo "$policy does not support $governor" >&2; return 1 ;;
		esac
	done

	for policy in /sys/devices/system/cpu/cpufreq/policy[0-9]*; do
		read -r current < "$policy/scaling_governor" || return 1
		[ "$current" = "$governor" ] && continue
		printf '%s\n' "$governor" > "$policy/scaling_governor" || return 1
	done
	return 0
}
