include $(TOPDIR)/rules.mk

PKG_NAME:=ath11k-firmware-ipq8074-g5
PKG_VERSION:=2.12.1460
PKG_RELEASE:=1

FW_RELEASE:=2.12-01460
PKG_SOURCE:=ath11k-firmware-$(FW_RELEASE).tar.zst
PKG_SOURCE_URL:=https://github.com/qosmio/upstream-wifi-fw/releases/download/$(FW_RELEASE)
PKG_HASH:=a2767b367a51e15c1ab4d303113a0d1e22e73adf727a418119f4509f0ef115dd
PKG_LICENSE:=Proprietary

include $(INCLUDE_DIR)/package.mk

FW_DIR:=ath11k-firmware-2.12.01460/IPQ8074/hw2.0/testing/2.12/WLAN.HK.$(FW_RELEASE)-QCAHKSWPL_SILICONZ-1

define Package/ath11k-firmware-ipq8074-g5
  SECTION:=firmware
  CATEGORY:=Firmware
  TITLE:=IPQ8074 ath11k testing firmware for Zyxel NBG7815
  CONFLICTS:=ath11k-firmware-ipq8074
endef

define Build/Prepare
	$(TAR) -C $(PKG_BUILD_DIR) -xf $(DL_DIR)/$(PKG_SOURCE) $(FW_DIR)
endef

define Build/Compile
endef

define Package/ath11k-firmware-ipq8074-g5/install
	$(INSTALL_DIR) $(1)/lib/firmware/IPQ8074
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/$(FW_DIR)/* $(1)/lib/firmware/IPQ8074/
endef

$(eval $(call BuildPackage,ath11k-firmware-ipq8074-g5))
