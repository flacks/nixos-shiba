# SPDX-License-Identifier: GPL-2.0-only
# Keep the source pin and compatibility edits separate from the boot profiles.
{ kernel, fetchzip }:
let
  rev = "0f4cb276261d7a272c2e96b5c3b2cd98241ea76d";
  files = fetchzip {
    name = "shiba-bcm4398-source";
    url = "https://gitlab.com/api/v4/projects/GrapheneOS%2Fkernel_pixel_6.1/repository/archive.tar.gz?sha=${rev}&path=private%2Fgoogle-modules%2Fwlan%2Fbcm4398";
    extension = "tar.gz";
    hash = "sha256-rFsUHSFW9fgK/AbjWVepcpUuSYKeau8VctzQyWSP41M=";
  };
in
kernel.overrideAttrs (old: {
  pname = "shiba-bcm4398-link-check";
  patches = old.patches ++ [ ./integration.patch ];
  postPatch = (old.postPatch or "") + ''
    target=drivers/net/wireless/broadcom/bcm4398
    test ! -e "$target"
    cp -r ${files}/private/google-modules/wlan/bcm4398 "$target"
    chmod -R u+w "$target"
    patch -d "$target" -p1 --fuzz=0 < ${./compat.patch}
  '';

  # First verify the complete unmodified handheld base. Enable wireless
  # only after that check and retain signed regulatory database checks.
  postConfigure = old.postConfigure + ''
    bash scripts/config --enable WIRELESS --enable WLAN --enable WLAN_VENDOR_BROADCOM \
      --enable PCI --enable PCI_MSI --disable PCI_HOST_GENERIC --disable PCIEPORTBUS \
      --disable USB_PCI --disable VIRTIO_PCI --disable VGA_ARB --enable FW_LOADER \
      --enable CFG80211 --enable CFG80211_REQUIRE_SIGNED_REGDB \
      --enable CFG80211_USE_KERNEL_REGDB_KEYS --enable SHIBA_BCM4398
    make "''${kernelMakeFlags[@]}" olddefconfig
    for key in SHIBA_BCM4398 PCI PCI_MSI FW_LOADER RTC_LIB CFG80211 \
        CFG80211_REQUIRE_SIGNED_REGDB CFG80211_USE_KERNEL_REGDB_KEYS; do
      grep -qx "CONFIG_$key=y" .config
    done
    grep -qx '# CONFIG_MODULES is not set' .config
    grep -qx 'CONFIG_EXTRA_FIRMWARE=""' .config
  '';

  # Check a full kernel link. Publish no boot image or kernel executable.
  installPhase = ''
    runHook preInstall
    test -s vmlinux
    mkdir -p "$out"
    for sym in dhd_module_init dhdpcie_pci_probe wl_cfg80211_ops nci_scan; do
      grep -E " [a-zA-Z] $sym(\..*)?$" System.map | cut -d' ' -f3 >> "$out/linked"
      grep -Eq "^$sym(\..*)?$" "$out/linked"
    done
    cp .config "$out/config"
    runHook postInstall
  '';
})
