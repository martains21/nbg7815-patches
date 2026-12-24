VERSION ?= latest
export VERSION
JOBS ?= 4
TARGET := openwrt/bin/targets/qualcommax/ipq807x
DEVICE := zyxel_nbg7815

.PHONY: baseline
baseline:
	python3 scripts/checkout.py
	cd openwrt && ./scripts/feeds update -a && ./scripts/feeds install -a
	printf '%s\n' CONFIG_TARGET_qualcommax=y CONFIG_TARGET_qualcommax_ipq807x=y \
		CONFIG_TARGET_qualcommax_ipq807x_DEVICE_$(DEVICE)=y CONFIG_PACKAGE_luci=y > openwrt/.config
	$(MAKE) -C openwrt defconfig
	grep -Fx CONFIG_TARGET_qualcommax_ipq807x_DEVICE_$(DEVICE)=y openwrt/.config
	$(MAKE) -C openwrt -j8 download
	$(MAKE) -C openwrt -j$(JOBS) || $(MAKE) -C openwrt -j1 V=s
	cd $(TARGET) && test -s *$(DEVICE)-squashfs-sysupgrade.bin && test -s *$(DEVICE)-squashfs-factory.bin && test -s *$(DEVICE)-initramfs-uImage.itb
