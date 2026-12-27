# nbg7815-patches
Unofficial patches for OpenWrt unsupported Zyxel NBG7815 functions

[Backup over SSH / Резервные копии настроек, eMMC и SPI](docs/backup.ru.md)

[Русская инструкция по сборке](docs/build.ru.md) · [Extroot](docs/storage.ru.md) · [Build in GitHub Actions](https://github.com/martains21/nbg7815-patches/actions/workflows/build.yml)

Use **Run workflow** with the default stable release or a numbered version. Scheduled builds check daily at 04:27 UTC. A successful scheduled build is cached by release and patch revision. A cache eviction can trigger a rebuild. A failed scheduled run opens a tracking issue if none is open. No release or installation is automatic. Verify the extracted files with `shasum -a 256 -c sha256sums`.

`PWM=true` requires FAN. This experimental alternative uses Linux pwm-gpio on GPIO21 at 25 kHz and pwm-fan with kernel thermal states 0/204/255. Full duty starts at 80 °C with 5 °C hysteresis. GPIO reference from [shaggitza](https://github.com/shaggitza/nbg7815-nss-builds). Confirm reliable spin-up on hardware before use. The normal GPIO fan is the default.

**`EXTENDED_STORAGE=true` rewrites GPT on compatible factory layouts.** **All p11 data is lost. No p11 or GPT backup is saved.** It removes partition 11 and grows ext4 on p10 to approximately 3.38 GiB with one additional reboot. Existing merged p10 is reused without repartitioning. Back up the entire device externally first. Select it again on upgrades. After a verified extroot boot the temporary previous upper and work directories are removed. Back up files outside sysupgrade coverage before upgrading. See [storage and recovery](docs/storage.ru.md). LuCI includes English (default) and Russian. Choose the language under System → System → Language and Style. `EXTRA_PACKAGES="htop curl"` selects additional feed packages. `PERSONAL=true` copies local ignored personal/files into the image only outside Actions. Keep private builds private. Project code is GPL-2.0-only unless individually marked otherwise. Upstream licenses and credits apply to imported files.

## Experimental backports for OpenWrt 25.12.7

On Linux with OpenWrt build prerequisites, run `make build VERSION=25.12.7` in a fresh checkout. The build downloads OpenWrt into a new directory named `openwrt`. Use `make baseline` for the upstream target with LuCI. The default version is the latest stable release.

For an existing clean source tree use these commands.

```sh
make check OPENWRT_DIR=/path/to/openwrt
make apply OPENWRT_DIR=/path/to/openwrt
```

SOFTFLOW, PWM, EXTENDED_STORAGE, PERSONAL and OPEN_WIFI default to false. STEERING defaults to auto. ATH212, ADAPTIVE, IDLE800, CPUFREQ and ETHERNET_DIAG default to true. WIFI defaults to 160. Use e.g. `LED=false` on both commands to omit the LED backport. The check is read-only. Conflicts stop the operation. Run `make defconfig` in OpenWrt after selecting the NBG7815 target to pick up its package defaults.

| Option | Board change | OpenWrt sources |
| --- | --- | --- |
| LED | LP5569 kernel package and nine RGB groups | [driver](https://github.com/openwrt/openwrt/commit/ef552acd9), [board](https://github.com/openwrt/openwrt/commit/ea62d98e7) |
| FAN | Legacy fanctld with named sensor discovery and per-group overrides | [cooling](https://github.com/openwrt/openwrt/commit/f29dfe25b) |
| THERMAL | Second I²C bus and TMP103 | [sensor](https://github.com/openwrt/openwrt/commit/f29dfe25b), [SPI fix](https://github.com/openwrt/openwrt/commit/04860d8c2) |

Backports by adaptation of work by André Valentin and Semih Baskan. The USB regulator change is excluded. Storage migration is disabled by default. Automatic Wi-Fi activation requires explicit opt-in. Hardware behavior, LED colors and fan thresholds require device tests. Do not deploy experimental images on a production router.


## Fan and RGB controls

[Охлаждение и сохранение PSKEY](docs/hardware.ru.md)

With PWM enabled, the kernel accepts independent full-speed requests from available TMP103 sensors (60/53 °C), the AQR113C (70/63 °C), WCSS A0/A1 and NSS Top (75/68 °C). These experimental thresholds are fixed across CPU profiles. Check Fan zone lines in nbg7815-diag for actual bindings.

The standard LuCI menu **System → Armor G5 hardware** uses UCI config `/etc/config/nbg7815`. Save & Apply triggers a service reload. The page only includes sections for enabled hardware. Set `LUCI_CONTROLS=false` to omit the menu, view and ACL while keeping CLI control. Standard LuCI packages are unchanged. The extra files are updated with the firmware.

The default fanctld uses Balanced and per-group start/stop thresholds from nbg7815.fan. Every five seconds it samples CPU, NSS, WCSS, ath11k, 10G PHY and board sensors. Three hot samples start cooling. Six cool samples and at least 120 seconds on are required to stop. At 85 °C, loss of the CPU cluster, or three consecutive failures of a discovered sensor, cooling is requested immediately. The legacy fanctld file controls Enabled and Debug only.

LuCI shows current readings, active limits, fan command, initial trigger and current hold reason. The experimental PWM alternative stays under kernel control and reports its own trips.

See the hardware guide for the thresholds by sensor. An explicit fanctld threshold overrides the profile. Check the command with `fanctl status`. Actual rotation requires separate verification.

For example, to change settings over SSH without rebooting:

```sh
uci set nbg7815.fan.profile='performance'
uci set nbg7815.bar.mode='manual'
uci set nbg7815.bar.color='cyan'
uci set nbg7815.bar.brightness='20'
uci commit nbg7815
/etc/init.d/nbg7815 reload
```

### Front panel

On a clean install automatic mode drives all nine groups at 25% brightness. In LuCI, open **System → Armor G5 hardware → Front panel**. The Status colors tab lets you change color, brightness and on/off duration for each event. Brightness zero disables the light. Leave an event's brightness empty to inherit the day level.

| Event | Color | On / off |
| --- | --- | --- |
| OpenWrt preinit | Blue | 400 ms |
| Normal | Blue | Steady |
| Offline | Orange | Steady |
| Firmware upgrade | Purple | 200 ms |
| Hardware error | Red | Steady |
| Failsafe | Red | 100 ms |
| Overheating | Orange | 250 ms |

Night mode uses the router's local clock. The default is off at 23:00 and back on at 07:00. Set the time zone and ensure clock synchronization. The interval includes the start and excludes the end. Equal start and end disable dimming. Errors, overheating and upgrades use day brightness at night unless you disable their exceptions. The early startup and failsafe hooks run before the writable configuration and clock are available. They use image defaults if the LP5569 driver can be loaded. Power-on and the bootloader are outside OpenWrt control.

Automatic mode checks the CPU cluster and available hwmon temperatures every five seconds between probes. Overheating starts at 90 °C and clears at 85 °C. These are display thresholds only. A failed temperature read, failed cooling setup or the presence of /tmp/nbg7815-error indicates an error. Upgrade takes priority over heat, then error, then connectivity. During sysupgrade, the kernel LED timer continues after user services stop.

Internet detection sends one ICMP echo to 1.1.1.1 roughly every 15 seconds, falling back to 9.9.9.9 and 2606:4700:4700::1111 on failure. Two failed rounds indicate offline, one success restores normal. Disable **Check Internet access** if ICMP is filtered or outbound checks are unwanted. This tests reachability, not DNS or application availability.

Static mode applies the chosen color and schedule. System mode returns control to OpenWrt LED rules. Boot, failsafe and upgrade are separate system events. Saved configurations without a mode retain their previous static color. To enable automatic mode after an upgrade:

```sh
uci set nbg7815.bar.mode='auto'
uci set nbg7815.bar.night='1'
uci commit nbg7815
/etc/init.d/nbg7815 reload
```

Check the last requested state with `nbg7815-diag`. A successful command does not confirm visible light.

## Optional performance controls

CPUFREQ exposes governor controls with schedutil as the initial setting. ETHERNET_DIAG adds ethtool-full. STEERING=auto uses IRQ-aware Adaptive by default. ADAPTIVE=false selects the upstream policy. STEERING=all or disabled takes precedence. SOFTFLOW seeds software flow offload on a new network. ATH212 selects IPQ8074 testing firmware 2.12-01460. Set ATH212=false to build with stock OpenWrt Wi-Fi firmware. IDLE800 adds the 800 MHz operating point at the same CPR level as 1017.6 MHz. Set IDLE800=false to use the stock frequency table. [Options and limitations](docs/build.ru.md). For example:

```sh
make build VERSION=25.12.7 CPUFREQ=true STEERING=all
```

* `CPUFREQ=true` adds governor selection in **System → Armor G5 hardware** if LuCI controls are included. The 25.12.7 qualcommax kernel already defaults to dynamic `schedutil`. Select `performance` to request higher clocks under kernel limits. This can increase power use and temperature. Changing the governor leaves the operating points, thermal limits and voltages untouched. To switch back over SSH:

  ```sh
  uci set nbg7815.cpu.governor='schedutil'
  uci commit nbg7815
  /etc/init.d/nbg7815 reload
  ```

* `STEERING=all` sets the standard OpenWrt packet steering mode to 2 on a clean installation with no explicit choice. OpenWrt can use all CPUs for eligible receive queues. Multi-queue devices may retain per-queue assignments. The existing smp_affinity service, firewall offloading and SQM settings are unchanged. Existing network configuration restored by sysupgrade is preserved. To return to the upstream default after using this option:

  ```sh
  uci -q delete 'network.@globals[0].packet_steering'
  uci commit network
  /etc/init.d/packet_steering reload
  ```

Use `nbg7815-diag` to inspect actual CPU policies, frequencies in kHz and RPS masks. Compare throughput, latency, temperatures and CPU utilization on the same setup before retaining a setting. No performance gain has been measured on the device yet.

## Initial wireless setup

`COUNTRY=PA` is the project default. Set the country of operation before building. The list in `scripts/countries.txt` comes from wireless-regdb 2026.09.03, pinned by OpenWrt 25.12.7. Existing UCI radio settings are preserved.

**OPEN_WIFI=true creates an unencrypted access point on the LAN without a timeout.** Anyone nearby may reach the setup interface and other LAN devices. Use this only in a controlled environment and immediately set an administrator password and Wi-Fi encryption. A factory reset or upgrade without settings starts setup again.

```sh
make build VERSION=25.12.7 COUNTRY=PA OPEN_WIFI=true
```

On a clean boot the built-in 2.4 and 5 GHz radios use `ArmorG5-XXXX`, where XXXX is the last four hexadecimal digits of the device MAC. A missing usable MAC leaves Wi-Fi disabled. The preinit hook checks for restored settings before creating a temporary marker. OpenWrt generates the persistent wireless configuration as each radio appears. The marker disappears on reboot. No timer turns off the configured AP.

## Wireless and Bluetooth

* `WIFI=160` installs an early boot service for the single 5 GHz radio layout. It uses the official 25.12.7 board file and checks the input and output SHA256 before replacing the overlay file. It leaves unknown files and saved configurations mentioning `wifi+2` alone. With no saved wireless configuration, the generator requests HE160 for a built-in 5 GHz radio advertising HE160 after a verified layout change. It leaves ART, AP enablement and the country setting alone. Verify the PHY capabilities with `iw phy` after reboot. HE160 additionally requires a permitted channel, a compatible client and AP settings.
* `WIFI=80` and `WIFI=stock` both keep the original two 5 GHz radios on 25.12.7. The switch is a build option. Changing builds with saved wireless settings may require reconfiguring the radios.
* `BLUETOOTH=true` includes the CSR8811 UART service and BlueZ tools. No bluetoothd auto-power policy is installed. The service reads missing PSKEY files from the other firmware slot if it still contains Zyxel firmware. It does not write to that partition. Without those files expect 4.1 instead of 4.2 and no Zyxel coexistence tuning. Inspect with `hciconfig -a` and `logread -e nbg7815-bluetooth`. Install bluez-daemon separately if needed.

Sources by André Valentin and Semih Baskan in ddimension/openwrt
[radio layout](https://github.com/ddimension/openwrt/commit/b75b50b),
[BCSP loader](https://github.com/ddimension/openwrt/commit/1513f99),
[stock PSKEY extraction](https://github.com/ddimension/openwrt/commit/ed2428c).
Full builds with Bluetooth enabled include the [vendor PSR pair](vendor/nbg7815/) after SHA-256 validation. No OEM slot is required. Use System → Armor G5 hardware → Bluetooth to start the adapter, scan, pair a device or forget a pairing. Use HTTPS for LuCI. The temporary BlueZ agent supports numeric PIN entry, passkeys, keyboard code display and explicit numeric comparison for the selected address. BlueZ stores pairing keys in /etc/bluetooth/keys. Protect backups accordingly. Autostart is disabled on clean installs. Use `hciconfig -a` to check the adapter state. The project GPL declaration does not cover these files. Separate redistribution permission has not been confirmed.

## Read-only diagnostics

Run `nbg7815-diag` on the router after boot. Disable inclusion with `DIAGNOSTICS=false`. The report shows the kernel, visible RGB controls, GPIO cooling command, hwmon temperatures, board layout, active channel widths when iw reports them, registered ath11k PHYs, Bluetooth UART and PSKEY file presence, and link speeds. It omits network credentials, MAC addresses and serial numbers. It does not measure fan RPM or test throughput. A present PSKEY file does not establish that the controller accepted it.
