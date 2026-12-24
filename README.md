# nbg7815-patches
Unofficial patches for OpenWrt unsupported Zyxel NBG7815 functions

## Experimental backports for OpenWrt 25.12.7

On Linux with OpenWrt build prerequisites, run `make build VERSION=25.12.7` in a fresh checkout. The build downloads OpenWrt into a new directory named `openwrt`. Use `make baseline` for the upstream target with LuCI. The default version is the latest stable release.

For an existing clean source tree use these commands.

```sh
make check OPENWRT_DIR=/path/to/openwrt
make apply OPENWRT_DIR=/path/to/openwrt
```

All three options default to true. Use e.g. `LED=false` on both commands to omit the LED backport. The check is read-only. Conflicts stop the operation. Run `make defconfig` in OpenWrt after selecting the NBG7815 target to pick up its package defaults.

| Option | Board change | OpenWrt sources |
| --- | --- | --- |
| LED | LP5569 kernel package and nine RGB groups | [driver](https://github.com/openwrt/openwrt/commit/ef552acd9), [board](https://github.com/openwrt/openwrt/commit/ea62d98e7) |
| FAN | GPIO fan and CPU thermal trip, experimental 65 °C on / 58 °C off | [cooling](https://github.com/openwrt/openwrt/commit/f29dfe25b) |
| THERMAL | Second I²C bus and TMP103 | [sensor](https://github.com/openwrt/openwrt/commit/f29dfe25b), [SPI fix](https://github.com/openwrt/openwrt/commit/04860d8c2) |

Backports by adaptation of work by André Valentin and Semih Baskan. The USB regulator change is excluded. No storage migration or automatic wireless activation. Hardware behavior, LED colors and fan thresholds require device tests. Do not deploy experimental images on a production router.
