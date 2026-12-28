# Zyxel Armor G5 (NBG7815) for OpenWrt

Unofficial board patches for OpenWrt 25.12.7. Hardware validation is in progress.
Keep a working recovery path and a verified [external backup](DEVELOPMENT.md#backup-over-ssh).

## Build and install

1. Open [Build in GitHub Actions](https://github.com/martains21/nbg7815-patches/actions/workflows/build.yml), select **Run workflow** and choose the branch and OpenWrt release. Use `develop` for current work.
2. Select features and the country where the router operates. Review the risks below before enabling storage migration or open Wi-Fi.
3. Download and unpack the artifact. Run `shasum -a 256 -c sha256sums` in the extracted directory. Check the build report and board name.
4. On compatible OpenWrt installations, upload the **sysupgrade.bin** for NBG7815 under **System → Backup / Flash Firmware**. Stop if validation fails. Never force an incompatible image. These steps do not cover installation from Zyxel firmware.

## Features

| Option | Effect |
| --- | --- |
| LED | Controls nine RGB groups, status colors, brightness and a night schedule. |
| FAN, THERMAL | Adds temperature sensing and fanctld cooling based on CPU, network, radio and board temperatures. LuCI shows the command and its trigger. |
| PWM | Replaces GPIO control with experimental kernel fan curves. Requires FAN and physical spin-up testing. |
| WIFI | Selects one 160 MHz-capable 5 GHz radio or the stock dual-radio layout. Changing layout can require wireless reconfiguration. |
| ATH212 | Uses IPQ8074 testing firmware 2.12-01460. Clear to use OpenWrt firmware. |
| BLUETOOTH | Bundles CSR8811 firmware and BlueZ. Start the adapter manually or enable it at boot. LuCI supports discovery, PIN entry and pairing. |
| CPUFREQ, IDLE800 | Exposes governor selection and adds an optional 800 MHz idle frequency. |
| ADAPTIVE, STEERING | Distributes receive processing across cores using IRQ placement or a fixed OpenWrt policy. |
| SOFTFLOW | Enables software flow offload on a fresh network configuration. |
| DIAGNOSTICS, ETHERNET_DIAG | Adds a read-only board report and optional ethtool link diagnostics. |
| LUCI_CONTROLS | Adds **System → Armor G5 hardware** for selected features. Standard LuCI packages update independently. |

## Before flashing

**OPEN_WIFI** creates an unencrypted LAN access point with no timeout on a clean boot. Secure Wi-Fi and set the administrator password immediately.

**EXTENDED_STORAGE** deletes factory p11 and rewrites GPT without a backup. It grows p10 to about 3.38 GiB with one extra reboot. A compatible merged p10 is reused. Select the same option on upgrades. Older firmware may format p10 during a clean flash. Read [storage and recovery](DEVELOPMENT.md#storage-and-recovery) first.

[Local build and controls](DEVELOPMENT.md) · [Changes](CHANGELOG.md)
