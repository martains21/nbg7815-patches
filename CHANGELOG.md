# Unreleased

* Select IPQ8074 firmware 2.12 through a board-specific package without editing OpenWrt firmware recipes.
* Read board features from a manifest and keep LuCI core files unchanged.
* Package Bluetooth services and factory PSKEY files separately. Verify installed firmware bytes.
* Consolidate test tools under tests and document backups in English.

# 0.9.2 (experimental)

* Enable the 800 MHz idle OPP by default, with IDLE800=false for the upstream table.
* Show selected build features and separate GPIO thresholds in LuCI. Reconcile missing control sections on upgrades.
* Install the board translation independently of luci-i18n-base-ru. Verify menu, ACL, view and cooling helper in images.

# 0.9.1 (experimental)

* Enable Adaptive steering by default on NBG7815. Keep explicit all/disabled selections and saved UCI overrides. Disable Adaptive to restore stock automatic steering.
* Document CPR voltage controls and a proposed one-shot recovery design. No voltage changes.

# 0.9.0 (experimental)

* Enable CPU governor controls and ethtool-full by default. Keep schedutil, stock steering and official radio firmware.
* Add opt-in adaptive IRQ-aware steering, software flow offload, ath11k 2.12-01460 and 800 MHz CPU OPP.
* Report effective IRQ placement and the installed radio firmware version. Check optional services and firmware in image verification.

# 0.8.0 (experimental)

* Request HE160 on initial setup only for the verified wide layout and a capable built-in 5 GHz radio.
* Report active channel widths separately from board capabilities. Preserve existing network configurations when enabling packet steering.

# 0.7.1 (experimental)

* Include the verified CSR8811 pair from vendor/nbg7815 in Bluetooth builds and check both paths in Actions artifacts.

# 0.7.0 (experimental)

* Support local-only embedding of a verified CSR8811 PSR pair without an inactive OEM slot. Document SSH installation for public builds.

# 0.6.1 (experimental)

* Initialize a freshly formatted merged p10 without rewriting GPT or resizing ext4.
* Recheck factory p11 after journal replay and force an offline ext4 check before growing p10.
* Test two consecutive p10 upgrades and interrupted migration guards.

# 0.6.0 (experimental)

* Balanced by default, three multi-sensor profiles, individual start/stop settings, minimum run time and sensor fault handling.
* Live LuCI temperatures, commanded fan state and cooling reasons, with separate read-only kernel PWM reporting.

# 0.5.0 (experimental)

* Restore fanctld for GPIO with direct ath11k and TMP103 readings, consecutive samples and LuCI thresholds.
* Keep the kernel PWM driver and its thermal maps as a separate build choice.

# 0.4.1 (experimental)

* Retire the previous overlay only until the replacement passes late boot checks.
* Preserve user data outside upper/work and leave older unmarked archives alone.

# 0.4.0 (experimental)

* Bind board, 10G PHY, WCSS and NSS Top sensors to the kernel fan and report active fan trips.
* Check local Bluetooth PSR files before skipping extraction from the stock slot.

# 0.3.0 (experimental)

* Opt-in factory GPT merge with verified p11 file copy and staged ext4 growth.
* Reuse existing merged p10 and previously managed p11 on upgrades.

# 0.2.1 (experimental)

* Recognize previously merged ext4 p10 and migrate legacy fstab without repartitioning.

# 0.2.0 (experimental)

* Optional automatic first-boot extroot on existing NBG7815 ext4 p11.
* Rebuild the writable layer on sysupgrade, retaining the previous one separately.
* Build standard and auto-extroot images independently on develop pushes.

# 0.1.0 (experimental)

* Modular NBG7815 backports with compatibility checks before compilation.
* RGB events and night schedule, thermal sensors, GPIO fan and optional PWM.
* Bluetooth initialization, radio layout selection and optional first-boot Wi-Fi.
* LuCI controls, CPU governor, packet steering and diagnostics.
* Optional extroot migration and standard OpenWrt backup instructions.
