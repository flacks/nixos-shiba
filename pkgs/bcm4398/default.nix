# SPDX-License-Identifier: GPL-2.0-only
# Keep the source pin and compatibility edits separate from the boot profiles.
{ kernel, fetchzip, runtime ? false, awake ? false }:
assert !awake || runtime;
kernel.overrideAttrs (old: {
  patches = old.patches ++ [ ./integration.patch ];
  postPatch = (old.postPatch or "") + (import ./source.nix {
    inherit fetchzip runtime;
    target = "drivers/net/wireless/broadcom/bcm4398";
  }) + (if awake then ''
    # Reuse the tested DHD teardown, including the ARP offload exclusion,
    # without selecting the RAM-only kernel or its suspend prerequisites.
    sed 's/CONFIG_SHIBA_RAM_WLAN_RADIO/CONFIG_SHIBA_WLAN_AWAKE_TEST/g' \
      ${./shiba-ram-radio.patch} | patch -d "$target" -p1 --fuzz=0
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-ram-carrier.patch}
    # Check enabled notifiers and keep the installed station unit inactive.
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-awake.patch}
    # Count streaming DMA and packet ownership only in restart test kernels.
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-packet-drain.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-pktid.patch}
  '' else "");
} // (if runtime then { } else {
  pname = "shiba-bcm4398-link-check";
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
}))
