include $(TOPDIR)/rules.mk

PKG_NAME:=nbg7815-bluetooth
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/nbg7815-bluetooth
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Zyxel NBG7815 CSR8811 controller
  DEPENDS:=+bluez-utils +bluez-daemon +ucode-mod-fs +nbg7815-bluetooth-firmware
endef

define Build/Compile
endef

define Package/nbg7815-bluetooth/install
	$(INSTALL_DIR) $(1)
	$(CP) ./files/. $(1)/
endef

$(eval $(call BuildPackage,nbg7815-bluetooth))
