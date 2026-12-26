#!/bin/sh
# netifd calls this hook with the standard LuCI packet_steering value.
mode=$1
flows=$(uci -q get 'network.@globals[0].steering_flows')
set -- "$mode"
case "$flows" in
	''|0|*[!0-9]*) ;;
	*) set -- -l "$flows" "$mode" ;;
esac
case "$mode" in
	''|1)
		if [ "$(cat /tmp/sysinfo/board_name)" = zyxel,nbg7815 ]; then
			/usr/libexec/platform/nbg7815-adaptive.uc "$@" && exit 0
			logger -t nbg7815-steering "Adaptive steering failed, restoring netifd policy"
		fi
		;;
esac
exec /usr/libexec/network/packet-steering.uc "$@"
