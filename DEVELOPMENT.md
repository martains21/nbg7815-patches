# Development

Use a fresh source tree for each feature combination. `EXTRA_PACKAGES="htop curl"` adds feed packages. `PERSONAL=true` copies ignored local files from `personal/files` during local builds only.

## Experimental backports for OpenWrt 25.12.7

On Linux with OpenWrt build prerequisites, run `make build VERSION=25.12.7` in a fresh checkout. The build downloads OpenWrt into a new directory named `openwrt`. Use `make baseline` for the upstream target with LuCI. The default version is the latest stable release.

For an existing clean source tree use these commands.

```sh
make check OPENWRT_DIR=/path/to/openwrt
make apply OPENWRT_DIR=/path/to/openwrt
```


| Option | Board change | OpenWrt sources |
| --- | --- | --- |
| LED | LP5569 kernel package and nine RGB groups | [driver](https://github.com/openwrt/openwrt/commit/ef552acd9), [board](https://github.com/openwrt/openwrt/commit/ea62d98e7) |
| FAN | Legacy fanctld with named sensor discovery and per-group overrides | [cooling](https://github.com/openwrt/openwrt/commit/f29dfe25b) |
| THERMAL | Second I²C bus and TMP103 | [sensor](https://github.com/openwrt/openwrt/commit/f29dfe25b), [SPI fix](https://github.com/openwrt/openwrt/commit/04860d8c2) |

Backports by adaptation of work by André Valentin and Semih Baskan. The USB regulator change is excluded. Storage migration is disabled by default. Automatic Wi-Fi activation requires explicit opt-in. Hardware behavior, LED colors and fan thresholds require device tests. Do not deploy experimental images on a production router.


## Fan and RGB controls

`PWM=true` requires FAN. This experimental alternative uses Linux pwm-gpio on GPIO21 at 25 kHz and pwm-fan with kernel thermal states 0/204/255. Full duty starts at 80 °C with 5 °C hysteresis. GPIO reference from [shaggitza](https://github.com/shaggitza/nbg7815-nss-builds). Confirm reliable spin-up on hardware before use. The normal GPIO fan is the default.

With PWM enabled, the kernel accepts independent full-speed requests from available TMP103 sensors (60/53 °C), the AQR113C (70/63 °C), WCSS A0/A1 and NSS Top (75/68 °C). These experimental thresholds are fixed across CPU profiles. Check Fan zone lines in nbg7815-diag for actual bindings.

The standard LuCI menu **System → Armor G5 hardware** uses UCI config `/etc/config/nbg7815`. Save & Apply triggers a service reload. The page only includes sections for enabled hardware. Set `LUCI_CONTROLS=false` to omit the menu, view and ACL while keeping CLI control. Standard LuCI packages are unchanged. The extra files are updated with the firmware.

The default fanctld uses Balanced and per-group start/stop thresholds from nbg7815.fan. Every five seconds it samples CPU, NSS, WCSS, ath11k, 10G PHY and board sensors. Three hot samples start cooling. Six cool samples and at least 120 seconds on are required to stop. At 85 °C, loss of the CPU cluster, or three consecutive failures of a discovered sensor, cooling is requested immediately. The legacy fanctld file controls Enabled and Debug only.

LuCI shows current readings, active limits, fan command, initial trigger and current hold reason. The experimental PWM alternative stays under kernel control and reports its own trips.

An explicit fanctld threshold overrides the profile. Check the command with `fanctl status`. Actual rotation requires separate verification.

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

CPUFREQ exposes governor controls with schedutil as the initial setting. ETHERNET_DIAG adds ethtool-full. STEERING=auto uses IRQ-aware Adaptive by default. ADAPTIVE=false selects the upstream policy. STEERING=all or disabled takes precedence. SOFTFLOW seeds software flow offload on a new network. ATH212 selects IPQ8074 testing firmware 2.12-01460. Set ATH212=false to build with stock OpenWrt Wi-Fi firmware. IDLE800 adds the 800 MHz operating point at the same CPR level as 1017.6 MHz. Set IDLE800=false to use the stock frequency table.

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

Sources by André Valentin and Semih Baskan in ddimension/openwrt
[radio layout](https://github.com/ddimension/openwrt/commit/b75b50b),
[BCSP loader](https://github.com/ddimension/openwrt/commit/1513f99),
[stock PSKEY extraction](https://github.com/ddimension/openwrt/commit/ed2428c).
Full builds with Bluetooth enabled include the [vendor PSR pair](vendor/nbg7815/) after SHA-256 validation. No OEM slot is required. Use System → Armor G5 hardware → Bluetooth to start the adapter, scan, pair a device or forget a pairing. Use HTTPS for LuCI. The temporary BlueZ agent supports numeric PIN entry, passkeys, keyboard code display and explicit numeric comparison for the selected address. BlueZ stores pairing keys in /etc/bluetooth/keys. Protect backups accordingly. Autostart is disabled on clean installs. Use `hciconfig -a` to check the adapter state. The project GPL declaration does not cover these files. Separate redistribution permission has not been confirmed.

## Read-only diagnostics

Run `nbg7815-diag` on the router after boot. Disable inclusion with `DIAGNOSTICS=false`. The report shows the kernel, visible RGB controls, GPIO cooling command, hwmon temperatures, board layout, active channel widths when iw reports them, registered ath11k PHYs, Bluetooth UART and PSKEY file presence, and link speeds. It omits network credentials, MAC addresses and serial numbers. It does not measure fan RPM or test throughput. A present PSKEY file does not establish that the controller accepted it.

## CSR8811 PSR files

These two unmodified files come from /etc/bluetooth in a Zyxel NBG7815 factory firmware backup. Both slots contained identical copies. The Bluetooth address is generated separately. SHA-256 digests are recorded in scripts/modules.py.

The project GPL license does not apply to these vendor files. No separate redistribution grant has been verified. See [Zyxel licensing information](https://www.zyxel.com/global/en/support/eula).

## Storage and recovery

The regular build and the layout C lab use different disk layouts. Keep the same storage option on every upgrade. Before leaving legacy firmware, assume its upgrade scripts can erase p10. Export data before starting.

1. On a factory disk, preinit checks the board, GPT, partition geometry and ext4 filesystems on p10 (nbg) and p11 (appdata). It checks a proposed sfdisk change before writing.
2. Migration records the UUID on p10, removes p11 and extends p10. Allow the extra reboot to finish. Do not interrupt power.
3. After boot check `block info`, `cat /proc/mounts` and `df -h /overlay`. Confirm that /dev/mmcblk0p10 backs /overlay before using /overlay/g5-data.
4. Use standard sysupgrade settings backup. Old overlay upper and work directories can be removed after successful activation. Keep independent copies of all persistent files.

If the layout is unexpected or the overlay is missing, stop. Record the serial boot log and partition table from RAM recovery before attempting any repair. There is no automatic GPT rollback.

## Backup over SSH

Run Bash on a trusted computer. Adjust the SSH address in each example. Protect all files as secrets. Check the archive contents before relying on it. LuCI also supports settings backup and restore. Installed package lists do not contain the packages themselves.

```bash
(
  set -eu
  umask 077
  router=root@192.168.1.1
  mkdir settings-g5
  cd settings-g5
  ssh -T "$router" 'sysupgrade -l' > files.txt
  ssh -T "$router" 'sysupgrade -k -b -' > settings.tar.gz.part
  gzip -t settings.tar.gz.part
  tar -tzf settings.tar.gz.part > contents.txt
  mv settings.tar.gz.part settings.tar.gz
  echo "Review contents.txt before relying on this backup."
)
```

For raw backups boot a trusted RAM-only recovery system. Stop if any eMMC partition is mounted, used for swap or backing a loop device. Verify the board and reserve at least 5 GiB locally.

```bash
ssh -T root@192.168.1.1 'cat /tmp/sysinfo/board_name /proc/partitions /proc/mounts /proc/swaps; losetup -a'
```

Stream the eMMC user area and compare a second read. Discard partial files. This excludes separate boot areas and SPI. Never upload a raw dump to LuCI.

```bash
(
  set -eu
  umask 077
  router=root@192.168.1.1
  mkdir emmc-g5
  cd emmc-g5
  sectors=$(ssh -T "$router" '
    set -e
    test "$(cat /tmp/sysinfo/board_name)" = zyxel,nbg7815
    test "$(cat /sys/block/mmcblk0/device/type)" = MMC
    test -b /dev/mmcblk0
    grep -Eq "^[^ ]+ / (tmpfs|rootfs|ramfs) " /proc/mounts
    if grep -Eq "mmcblk0|/dev/loop| /overlay " /proc/mounts /proc/swaps; then exit 1; fi
    cat /sys/block/mmcblk0/size')
  case "$sectors" in ''|*[!0-9]*) exit 1 ;; esac
  test "$sectors" -gt 0
  ssh -T "$router" 'cat /dev/mmcblk0' > emmc.img.part
  test "$(wc -c < emmc.img.part)" -eq "$((sectors * 512))"
  ssh -T "$router" 'sha256sum /dev/mmcblk0' > source.sha256
  read -r hash device < source.sha256
  test "$device" = /dev/mmcblk0
  printf '%s  emmc.img.part\n' "$hash" > check.sha256
  if command -v sha256sum >/dev/null; then sha256sum -c check.sha256
  else shasum -a 256 -c check.sha256; fi
  mv emmc.img.part emmc.img
  printf '%s  emmc.img\n' "$hash" > SHA256SUMS
  echo "Verified. Keep emmc.img and SHA256SUMS."
)
```

Save exported SPI partitions separately in the same RAM session. They may omit gaps and contain device-specific calibration. Never concatenate them into a flash image or restore them to another router.

```bash
(
  set -eu
  umask 077
  router=root@192.168.1.1
  mkdir spi-g5
  cd spi-g5
  ssh -T "$router" 'cat /proc/mtd' > partitions.txt
  grep -q '"0:art"' partitions.txt
  while read -r name size erase label; do
    case "$name" in mtd[0-9]*:) ;; *) continue ;; esac
    part=${name%:}
    [[ "$part" =~ ^mtd[0-9]+$ && "$size" =~ ^[0-9a-fA-F]+$ ]] || exit 1
    ssh -nT "$router" "cat /dev/${part}ro" > "$part.bin.part"
    test "$(wc -c < "$part.bin.part")" -eq "$((16#$size))"
    mv "$part.bin.part" "$part.bin"
  done < partitions.txt
  if command -v sha256sum >/dev/null; then sha256sum *.bin > SHA256SUMS
  else shasum -a 256 *.bin > SHA256SUMS; fi
)
```

## Testing

Run `python3 -m unittest discover -s tests`, `python3 -m unittest discover -s tests/firmware` and `node tests/test_cooling_ui.js`. For extracted artifacts use `python3 tests/firmware/images.py dist --revision "$(git rev-parse HEAD)"`. The automated ARM64 lab uses `python3 tests/qemu/ci.py dist` with the auto-extroot artifact. QEMU checks emulated storage and boot scripts. It cannot verify physical GPIO, RF performance or the installed bootloader.

## Clean installation from official OpenWrt

Keep gzip FIT kernels and the factory 6 MiB kernel and 60 MiB rootfs limits.
Both tested factory APPSBL compression dispatchers reject LZMA even though
their name tables contain it.

Run `python3 tests/qemu/stock.py "$lab" "$STOCK" --target "$IMAGE"` with
the prepared inputs below. The lab uses the pinned official 25.12.7
metadata check and eMMC upgrade scripts. It simulates board identity,
bootconfig and virtio device names. It checks both slots on factory,
merged and B disks, including the reset marker after SquashFS.
It does not run LuCI, procd or the target Qualcomm kernel.

The official writer leaves GPT and the beginning of p10 unchanged.
A clean flash alone cannot convert factory GPT to B or clear an old
p10 overlay. Do not mount that overlay as a fresh system without
handling the clean-install marker. Legacy writers may format p10 instead.

## Comparing eMMC layouts

The disk models in `tests/qemu/native.py` use MiB and 512-byte sectors.
They do not change production images. B, D12 and D16 use p10 for
`rootfs_data` and keep p1 as backup. Only C uses p1 for data.

| Model | Kernel per slot | Rootfs per slot | Changes to factory p2–p9 |
| --- | ---: | ---: | --- |
| B | 6 | 60 | None |
| D12 | 12 | 54 | Moves both rootfs starts by 6 MiB |
| D16 | 16 | 50 | Moves both rootfs starts by 10 MiB |
| C | 16 | 128 | Relocates both complete slots |

Run `python3 tests/qemu/native.py "$lab" D12 ext4` with prepared lab inputs.
The test writes simulated upgrade data offline and boots an ARM64 guest.
The bootloader probe below checks both slot lookups for every model.
Neither test proves physical boot or compatibility with third-party installers.
D requires rewriting both root filesystems. Editing GPT alone would point
inside the old SquashFS images.

## Layout B installer experiment

**Lab only. Do not flash hardware.** The one-time installer discards
p10 and p11 data. No rollback or power-loss recovery is provided.
The original slot may already have been overwritten when the installer
rejects an unsupported disk or saved settings. Recovery may require UART.
For PARTUUID boots the B profile resolves the mounted root device through
sysfs and limits the partition search to that disk. The lab tests a second
disk with an identically named partition that enumerates first.

[Rockchip](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/rockchip/armv8/base-files/lib/upgrade/platform.sh)
and [MT7623](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/mediatek/mt7623/base-files/lib/upgrade/platform.sh)
include full-disk writers in the running firmware. The official
[NBG7815 writer](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/qualcommax/ipq807x/base-files/lib/upgrade/platform.sh)
accepts a kernel and rootfs. The installer uses a temporary SquashFS
as rootfs and shares the final gzip FIT. It pivots into RAM, unmounts
the slot and checks the clean-install marker before changing the disk.

On exact factory or merged layouts the installer renames p1 to backup,
retains its contents and keeps p2–p9 boundaries and GUIDs. It converts
p10 to rootfs_data, consuming p11 if present. An existing B disk skips
the GPT write. The installer resets p10, replaces its own rootfs with
the embedded system, verifies the write and reboots. Standard fstools
initializes p10. The other firmware slot is not converted.

### Build and test both B images

Use a fresh checkout for the source build. The separate Layout B lab workflow
builds the selected board modules on OpenWrt 25.12.7 with legacy Extroot
disabled. Successful jobs keep test artifacts in Actions. The B system uses OpenWrt
compatibility version 2.0. Its upgrade script also checks GPT and rejects
the installer or a stock image before switching to RAM.

Use the Linux dependencies and STOCK download below. The installer uses
version 1.0 because LuCI runs the stock image check before the user can
clear Keep settings. Both checks must pass without force. The installer
is incomplete until fwtool appends the metadata.

```sh
make layout-b
lab=$(mktemp -d)
PYTHONPATH=tests/qemu python3 -c 'from pathlib import Path; import ci, sys; ci.prepare(Path(sys.argv[1]), writer=True)' "$lab"
export PATH="$PWD/openwrt/staging_dir/host/bin:$PATH"
python3 installer/build_b.py "$lab" openwrt/bin/targets/qualcommax/ipq807x/*zyxel_nbg7815-squashfs-sysupgrade.bin "$lab/pair"
fwtool -I "$lab/pair/b-install-ERASE.json" "$lab/pair/b-install-ERASE.bin"
python3 tests/qemu/stock.py "$lab" "$STOCK" --target "$lab/pair/b-install-ERASE.bin"
python3 tests/qemu/pair.py "$lab" "$STOCK" "$lab/pair"
python3 tests/qemu/layout_b.py "$lab" "$lab/pair/b-install-ERASE.bin"
```

The installer test substitutes virtio and the board identity. It interrupts
the guest after synced GPT and p10 writes. This does not cover a torn GPT
or interrupted rootfs replacement. The installed-system test replaces
Qualcomm kernel modules with ARM virt modules and adds a preinit probe.
The upgrade test simulates bootconfig, runs board detection and verifies
the generated compatibility version. It captures a real sysupgrade backup,
checks its restoration on p10 and repeats the boot after a clean upgrade.
None of these tests runs the physical bootloader or LuCI.

### Recovery and board checks

Run `make recovery-b` in a separate clean checkout. Only the initramfs FIT
from this build belongs in the recovery artifact. The lab checks its embedded
archive for LuCI, SSH, SCP, DHCP, GPT and filesystem tools. The B upgrade
guard still applies. Recovery cannot automatically repair a damaged GPT
or install B on a factory map. Keep both bootloader copies untouched.

Before any flash, confirm serial access, boot the recovery FIT in RAM and
verify LAN access on an isolated network. Record the results of these
read-only checks from the recovery shell.

```sh
cat /proc/cmdline /proc/mtd /proc/mounts
lsblk
sfdisk --verify /dev/mmcblk0
sfdisk --dump /dev/mmcblk0
```

Stop if the layout differs from the verified maps, the recovery system
mounts persistent storage writable, or the boot slot cannot be identified.
Do not force a rejected image. After a hardware test of the default B build,
run the read-only acceptance checks from the repository.

```sh
ssh root@192.168.1.1 'sh -s -- layout-b' < tests/firmware/on_device.sh
```

## NBG7815 layout C experiment

**Lab only.** The FIT in this experiment boots a separate RAM disk. It is not a
LuCI upgrade. It contains a modified OpenWrt 25.12.7 baseline, without the
project feature set. Neither the physical boot path nor power-loss recovery
has been validated. Do not write it to a router.

The installer accepts the exact factory layout or layout C on 7,405,568
512-byte sectors. It rejects the older merged p10. On factory conversion it
relocates the two header and WIFIFW partitions, replaces the GPT, and writes
both firmware slots. Reinstallation on C keeps the GPT. Both paths destroy
existing settings, user files and the OEM recovery layout. No automatic
rollback is provided. Disconnect external drives. With PARTUUID boot and
global partition scanning, another rootfs_data partition can be selected.

The stock APPSBL partition parser and kernel command builder can be tested
using an owner-supplied backup and Unicorn 2 on Linux. Only two hash-pinned
ELFs are read. The emulator supplies virtual sector reads and allocation.
It does not run a full boot, verify DDR placement or exercise the physical MMC.

```sh
python3 tests/qemu/bootloader.py "$BACKUP_ZIP"
```

### Build and test

Use an unmodified openwrt/ checkout at v25.12.7. On Linux install Python 3.12,
cpio, patch, squashfs-tools, dtc, u-boot-tools, fdisk, e2fsprogs and QEMU ARM.
Use the [OpenWrt NBG7815 sysupgrade image](https://downloads.openwrt.org/releases/25.12.7/targets/qualcommax/ipq807x/openwrt-25.12.7-qualcommax-ipq807x-zyxel_nbg7815-squashfs-sysupgrade.bin)
as STOCK. The builder checks its SHA-256. Build in an isolated Linux environment
that preserves root ownership and symlinks.

```sh
lab=$(mktemp -d)
PYTHONPATH=tests/qemu python3 -c 'import ci,sys,pathlib; ci.prepare(pathlib.Path(sys.argv[1]))' "$lab"
python3 tests/qemu/installer.py "$lab"
python3 tests/qemu/installer.py "$lab" --firmware "$STOCK"
python3 installer/build.py "$lab" "$STOCK" "$lab/nbg7815-c-lab.itb"
dumpimage -T flat_dt -p 1 -o "$lab/ram.cpio" "$lab/nbg7815-c-lab.itb"
mkdir "$lab/extracted"
(cd "$lab/extracted" && cpio -id < ../ram.cpio)
python3 tests/qemu/fit_probe.py "$lab" "$lab/extracted"
```

The bootable QEMU fixture uses an ARM SystemReady kernel and a marker in
each HLOS slot. It exercises sysupgrade backup, board upgrade functions
with a simulated bootconfig byte, the eMMC writer and native overlay restore.
The firmware test compares real slot contents without executing the Qualcomm
kernel. The FIT probe adapts the extracted RAM disk to virtio and supplies
simulated console responses. It checks refusal, installation and reinstallation.

Before hardware use, verify the bootloader's external initrd support, serial
console, recovery procedure, both boot slots, stock bootconfig values and
the ability to load a matching C-aware upgrade. The installer slot archive
has no sysupgrade metadata. It must not be used for subsequent upgrades.
