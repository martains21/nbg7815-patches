# Development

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
python3 verification/direct/bootloader.py "$BACKUP_ZIP"
```

### Build and test

Use an unmodified openwrt/ checkout at v25.12.7. On Linux install Python 3.12,
cpio, patch, squashfs-tools, dtc, u-boot-tools, fdisk, e2fsprogs and QEMU ARM.
Use the [OpenWrt NBG7815 sysupgrade image](https://downloads.openwrt.org/releases/25.12.7/targets/qualcommax/ipq807x/openwrt-25.12.7-qualcommax-ipq807x-zyxel_nbg7815-squashfs-sysupgrade.bin)
as STOCK. The builder checks its SHA-256. Build in an isolated Linux environment
that preserves root ownership and symlinks.

```sh
lab=$(mktemp -d)
PYTHONPATH=verification/direct python3 -c 'import ci,sys,pathlib; ci.prepare(pathlib.Path(sys.argv[1]))' "$lab"
python3 verification/direct/installer.py "$lab"
python3 verification/direct/installer.py "$lab" --firmware "$STOCK"
python3 installer/build.py "$lab" "$STOCK" "$lab/nbg7815-c-lab.itb"
dumpimage -T flat_dt -p 1 -o "$lab/ram.cpio" "$lab/nbg7815-c-lab.itb"
mkdir "$lab/extracted"
(cd "$lab/extracted" && cpio -id < ../ram.cpio)
python3 verification/direct/fit_probe.py "$lab" "$lab/extracted"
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
