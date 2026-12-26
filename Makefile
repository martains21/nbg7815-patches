VERSION ?= latest
export VERSION
JOBS ?= 4
TARGET := openwrt/bin/targets/qualcommax/ipq807x
DEVICE := zyxel_nbg7815

OPENWRT_DIR ?= openwrt
LED ?= true
FAN ?= true
THERMAL ?= true
BLUETOOTH ?= true
LOCAL_PSKEY ?= false
export BLUETOOTH LOCAL_PSKEY
DIAGNOSTICS ?= true
WIFI ?= 160
LUCI_CONTROLS ?= true

.PHONY: baseline build check apply compile
check apply:
	python3 scripts/modules.py $@ "$(OPENWRT_DIR)" --led "$(LED)" --fan "$(FAN)" --thermal "$(THERMAL)" \
		--bluetooth "$(BLUETOOTH)" --wifi "$(WIFI)" --diagnostics "$(DIAGNOSTICS)" --luci "$(LUCI_CONTROLS)"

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
