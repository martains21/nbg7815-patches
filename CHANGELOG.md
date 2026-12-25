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
