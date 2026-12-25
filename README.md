# nbg7815-patches
Unofficial patches for OpenWrt unsupported Zyxel NBG7815 functions

## Experimental backports for OpenWrt 25.12.7

On Linux with OpenWrt build prerequisites, run `make build VERSION=25.12.7` in a fresh checkout. The build downloads OpenWrt into a new directory named `openwrt`. Use `make baseline` for the upstream target with LuCI. The default version is the latest stable release.

For an existing clean source tree use these commands.

```sh
make check OPENWRT_DIR=/path/to/openwrt
make apply OPENWRT_DIR=/path/to/openwrt
```

Hardware and diagnostic options default to true. OPEN_WIFI defaults to false. WIFI defaults to 160. Use e.g. `LED=false` on both commands to omit the LED backport. The check is read-only. Conflicts stop the operation. Run `make defconfig` in OpenWrt after selecting the NBG7815 target to pick up its package defaults.

| Option | Board change | OpenWrt sources |
| --- | --- | --- |
| LED | LP5569 kernel package and nine RGB groups | [driver](https://github.com/openwrt/openwrt/commit/ef552acd9), [board](https://github.com/openwrt/openwrt/commit/ea62d98e7) |
| FAN | GPIO fan and CPU thermal trip, experimental 65 °C on / 58 °C off | [cooling](https://github.com/openwrt/openwrt/commit/f29dfe25b) |
| THERMAL | Second I²C bus and TMP103 | [sensor](https://github.com/openwrt/openwrt/commit/f29dfe25b), [SPI fix](https://github.com/openwrt/openwrt/commit/04860d8c2) |

Backports by adaptation of work by André Valentin and Semih Baskan. The USB regulator change is excluded. No storage migration. Automatic Wi-Fi activation requires explicit opt-in. Hardware behavior, LED colors and fan thresholds require device tests. Do not deploy experimental images on a production router.


## Fan and RGB controls

The standard LuCI menu **System → Armor G5 hardware** uses UCI config `/etc/config/nbg7815`. Save & Apply triggers a service reload. The page only includes sections for enabled hardware. Set `LUCI_CONTROLS=false` to omit the menu, view and ACL while keeping CLI control. Standard LuCI packages are unchanged. The extra files are updated with the firmware.

| FAN_PROFILE | Start / stop | Purpose |
| --- | --- | --- |
| silent | 75 / 68 °C | Later fan start |
| balanced | 65 / 58 °C | Default |
| performance | 55 / 48 °C | Earlier fan start |

Before the service starts, the kernel uses the Balanced trip. The service changes only the CPU cluster active trip linked to gpio-fan. A missing binding or unexpected hysteresis leaves kernel settings unchanged. Check the actual state with `nbg7815-diag` and inspect the system log for errors. The thresholds are experimental.

For example, to change settings over SSH without rebooting:

```sh
uci set nbg7815.fan.profile='performance'
uci set nbg7815.bar.color='cyan'
uci set nbg7815.bar.brightness='20'
uci commit nbg7815
/etc/init.d/nbg7815 reload
```

All nine groups share a color (blue, green, red, purple, cyan or white) and brightness from 0 to 100. Zero turns them off. Choose `system` to stop applying custom colors when using standard OpenWrt LED rules. The last color remains until the next LED rule runs.

## Initial wireless setup

`COUNTRY=PA` is the project default. Set the country of operation before building. The list in `scripts/countries.txt` comes from wireless-regdb 2026.09.03, pinned by OpenWrt 25.12.7. Existing UCI radio settings are preserved.

**OPEN_WIFI=true creates an unencrypted access point on the LAN without a timeout.** Anyone nearby may reach the setup interface and other LAN devices. Use this only in a controlled environment and immediately set an administrator password and Wi-Fi encryption. A factory reset or upgrade without settings starts setup again.

```sh
make build VERSION=25.12.7 COUNTRY=PA OPEN_WIFI=true
```

On a clean boot the built-in 2.4 and 5 GHz radios use `ArmorG5-XXXX`, where XXXX is the last four hexadecimal digits of the device MAC. A missing usable MAC leaves Wi-Fi disabled. The preinit hook checks for restored settings before creating a temporary marker. OpenWrt generates the persistent wireless configuration as each radio appears. The marker disappears on reboot. No timer turns off the configured AP.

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
