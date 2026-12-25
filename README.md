# nbg7815-patches
Unofficial patches for OpenWrt unsupported Zyxel NBG7815 functions

## Experimental backports for OpenWrt 25.12.7

On Linux with OpenWrt build prerequisites, run `make build VERSION=25.12.7` in a fresh checkout. The build downloads OpenWrt into a new directory named `openwrt`. Use `make baseline` for the upstream target with LuCI. The default version is the latest stable release.

For an existing clean source tree use these commands.

```sh
make check OPENWRT_DIR=/path/to/openwrt
make apply OPENWRT_DIR=/path/to/openwrt
```

Boolean options default to true. WIFI defaults to 160. Use e.g. `LED=false` on both commands to omit the LED backport. The check is read-only. Conflicts stop the operation. Run `make defconfig` in OpenWrt after selecting the NBG7815 target to pick up its package defaults.

| Option | Board change | OpenWrt sources |
| --- | --- | --- |
| LED | LP5569 kernel package and nine RGB groups | [driver](https://github.com/openwrt/openwrt/commit/ef552acd9), [board](https://github.com/openwrt/openwrt/commit/ea62d98e7) |
| FAN | GPIO fan and CPU thermal trip, experimental 65 °C on / 58 °C off | [cooling](https://github.com/openwrt/openwrt/commit/f29dfe25b) |
| THERMAL | Second I²C bus and TMP103 | [sensor](https://github.com/openwrt/openwrt/commit/f29dfe25b), [SPI fix](https://github.com/openwrt/openwrt/commit/04860d8c2) |

Backports by adaptation of work by André Valentin and Semih Baskan. The USB regulator change is excluded. No storage migration or automatic wireless activation. Hardware behavior, LED colors and fan thresholds require device tests. Do not deploy experimental images on a production router.


## Wireless and Bluetooth

* `WIFI=160` installs an early boot service for the single 5 GHz radio layout. It uses the official 25.12.7 board file and checks the input and output SHA256 before replacing the overlay file. It leaves unknown files and saved configurations mentioning `wifi+2` alone. It does not change ART, force a channel width, enable an AP or change the country. Verify the PHY capabilities with `iw phy` after reboot. HE160 additionally requires a permitted channel, a compatible client and AP settings.
* `WIFI=80` and `WIFI=stock` both keep the original two 5 GHz radios on 25.12.7. The switch is a build option. Changing builds with saved wireless settings may require reconfiguring the radios.
* `BLUETOOTH=true` includes the CSR8811 UART service and BlueZ tools. No bluetoothd auto-power policy is installed. The service reads missing PSKEY files from the other firmware slot if it still contains Zyxel firmware. It does not write to that partition. Without those files expect 4.1 instead of 4.2 and no Zyxel coexistence tuning. Inspect with `hciconfig -a` and `logread -e nbg7815-bluetooth`. Install bluez-daemon separately if needed.

Sources by André Valentin and Semih Baskan in ddimension/openwrt
[radio layout](https://github.com/ddimension/openwrt/commit/b75b50b),
[BCSP loader](https://github.com/ddimension/openwrt/commit/1513f99),
[stock PSKEY extraction](https://github.com/ddimension/openwrt/commit/ed2428c).
No stock PSKEYs or alternate board binaries are bundled in this repository.

## Read-only diagnostics

Run `nbg7815-diag` on the router after boot. Disable inclusion with `DIAGNOSTICS=false`. The report shows the kernel, visible RGB controls, GPIO cooling command, hwmon temperatures, board layout, registered ath11k PHYs, Bluetooth UART and PSKEY file presence, and link speeds. It omits network credentials, MAC addresses and serial numbers. It does not measure fan RPM or test throughput. A present PSKEY file does not establish that the controller accepted it.
