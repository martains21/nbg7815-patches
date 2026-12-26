include $(TOPDIR)/rules.mk

PKG_NAME:=nbg7815-pair
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/nbg7815-pair
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Temporary BlueZ pairing agent for Armor G5
  DEPENDS:=+glib2 +libjson-c +bluez-daemon +rpcd
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CPPFLAGS) $(TARGET_CFLAGS) \
		-I$(STAGING_DIR)/usr/include/glib-2.0 -I$(STAGING_DIR)/usr/lib/glib-2.0/include \
		$(PKG_BUILD_DIR)/agent.c $(TARGET_LDFLAGS) -lgio-2.0 -lgobject-2.0 -lglib-2.0 -ljson-c \
		-o $(PKG_BUILD_DIR)/nbg7815.pair
endef

define Package/nbg7815-pair/install
	$(INSTALL_DIR) $(1)/usr/libexec/rpcd
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/nbg7815.pair $(1)/usr/libexec/rpcd/
endef

$(eval $(call BuildPackage,nbg7815-pair))
