VERSION ?= latest
# Keep project command-line overrides out of OpenWrt and Linux submakes.
MAKEOVERRIDES :=
unexport VERSION
JOBS ?= 4
TARGET := openwrt/bin/targets/qualcommax/ipq807x
DEVICE := zyxel_nbg7815

OPENWRT_DIR ?= openwrt

.PHONY: baseline build check apply compile
check apply:
	python3 scripts/modules.py $@ "$(OPENWRT_DIR)"

.PHONY: layout-b recovery-b
layout-b:
	VERSION=25.12.7 python3 scripts/checkout.py
	$(MAKE) build-prepare EXTENDED_STORAGE=false
	python3 installer/profile_b.py
	$(MAKE) compile EXTENDED_STORAGE=false

# Build in a fresh tree so rescue tools never enter the regular sysupgrade.
recovery-b:
	VERSION=25.12.7 python3 scripts/checkout.py
	python3 installer/profile_b.py
	$(MAKE) compile PERSONAL=false EXTRA_PACKAGES="dropbear dnsmasq sfdisk lsblk e2fsprogs kmod-fs-ext4 f2fs-tools"
	grep -Fx CONFIG_DROPBEAR_SCP=y openwrt/.config
	mkdir -p dist/lab
	cp $(TARGET)/*$(DEVICE)-initramfs-uImage.itb dist/lab/b-recovery.itb

baseline build: export VERSION := $(VERSION)
baseline build:
	python3 scripts/checkout.py
	$(MAKE) $@-prepare
	$(MAKE) compile

.PHONY: baseline-prepare build-prepare
baseline-prepare:

build-prepare:
	python3 -m unittest discover -s tests
	$(MAKE) check OPENWRT_DIR=openwrt
	$(MAKE) apply OPENWRT_DIR=openwrt

compile:
	cd openwrt && ./scripts/feeds update -a && ./scripts/feeds install -a
	printf '%s\n' CONFIG_TARGET_qualcommax=y CONFIG_TARGET_qualcommax_ipq807x=y \
		CONFIG_TARGET_qualcommax_ipq807x_DEVICE_$(DEVICE)=y CONFIG_PACKAGE_luci=y > openwrt/.config
	python3 scripts/configure.py
	$(MAKE) -C openwrt defconfig
	grep -Fx CONFIG_TARGET_qualcommax_ipq807x_DEVICE_$(DEVICE)=y openwrt/.config
	python3 scripts/check_config.py
	$(MAKE) -C openwrt -j8 download
	$(MAKE) -C openwrt -j$(JOBS) || $(MAKE) -C openwrt -j1 V=s
	cd $(TARGET) && test -s *$(DEVICE)-squashfs-sysupgrade.bin && test -s *$(DEVICE)-squashfs-factory.bin && test -s *$(DEVICE)-initramfs-uImage.itb
