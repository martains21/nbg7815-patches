include $(TOPDIR)/rules.mk

PKG_NAME:=nbg7815-bluetooth-firmware
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=Proprietary

include $(INCLUDE_DIR)/package.mk

define Package/nbg7815-bluetooth-firmware
  SECTION:=firmware
  CATEGORY:=Firmware
  TITLE:=Zyxel NBG7815 CSR8811 factory PSKEY files
endef

define Build/Compile
endef

define Package/nbg7815-bluetooth-firmware/install
	$(INSTALL_DIR) $(1)/etc/bluetooth
	$(INSTALL_DATA) ./files/csr8x11-a12-bt4.2-patch.psr ./files/csr8x11-coex.psr $(1)/etc/bluetooth/
endef

$(eval $(call BuildPackage,nbg7815-bluetooth-firmware))
