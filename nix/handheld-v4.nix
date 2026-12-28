# SPDX-License-Identifier: GPL-2.0-only
# Android v4 supplies an external init_boot. Keep the validated first stage
# with the kernel instead, so this trial needs only a temporary boot.img.
{ kernel, initialRamdisk, maintenance ? false, keymint ? false, keymintTest ? false
, reconnect ? false, readyTest ? false, geometryTest ? false, storageProbe ? false, storageFirst ? false
, storageCounter ? false, storageThird ? false, storageLast ? false, storagePair ? false, storageWalk ? false, storageOpen ? false, storageMissing ? false, storageFallback ? false, storageReady ? false, storageGenerate ? false, storageFollow ? false, developmentRoot ? false
, gauge ? false, sideKeys ? false, wlanPhyTest ? false, wlanRetainTest ? false, wlanReleaseTest ? false, wlanHost ? false, wlanTransport ? false
, wlanMsiPreflight ? false, wlanAttach ? false, wlanClient ? false, wlanAwake ? false, wlanFreezer ? false, wlanSlab ? false, fetchzip ? null }:
let
  inTree = kernel.version == "7.3.11";
  baseKernel = if wlanClient then import ../pkgs/bcm4398 {
    inherit kernel fetchzip;
    runtime = true;
    awake = wlanAwake;
  } else kernel;
  autoGauge = developmentRoot && !gauge && !sideKeys && !wlanPhyTest;
  generate = storageGenerate || storageFollow;
  ready = storageReady || generate;
  fallback = storageFallback || ready;
  missing = storageMissing || fallback;
  opened = storageOpen || missing;
  walk = storageWalk || opened;
  pair = storagePair || walk;
  last = storageLast || pair;
  third = storageThird || last;
  counter = storageCounter || third;
  reader = storageFirst || counter;
  usb = reconnect || readyTest || geometryTest || storageProbe || reader;
  trusty = keymint || keymintTest || storageProbe || reader;
  profiles = [ maintenance keymint keymintTest reconnect readyTest geometryTest storageProbe storageFirst storageCounter storageThird storageLast storagePair storageWalk storageOpen storageMissing storageFallback storageReady storageGenerate storageFollow ];
in
assert !developmentRoot || storageFollow;
assert !gauge || (developmentRoot && !sideKeys && !wlanPhyTest);
assert !sideKeys || (developmentRoot && !wlanPhyTest);
assert !wlanPhyTest || developmentRoot;
assert !wlanRetainTest || wlanPhyTest;
assert !wlanReleaseTest || wlanRetainTest;
assert !wlanHost || wlanReleaseTest;
assert !wlanTransport || wlanHost;
assert !wlanMsiPreflight || wlanTransport;
assert !wlanAttach || wlanClient;
assert !wlanSlab || wlanFreezer;
assert !wlanFreezer || wlanAwake;
assert !wlanAwake || (wlanClient && !wlanAttach);
assert !wlanClient || (wlanHost && !wlanTransport && fetchzip != null);
assert !inTree || (wlanClient && !wlanAwake && !wlanAttach && developmentRoot);
assert builtins.length (builtins.filter (x: x) profiles) <= 1;
baseKernel.overrideAttrs (old: {
  pname = if maintenance then "shiba-slot-maintenance"
    else if storageProbe then "shiba-storage-probe"
    else if storageFirst then "shiba-storage-first"
    else if storageCounter then "shiba-storage-counter"
    else if storageThird then "shiba-storage-third"
    else if storageLast then "shiba-storage-last"
    else if storagePair then "shiba-storage-pair"
    else if storageWalk then "shiba-storage-walk"
    else if storageOpen then "shiba-storage-open"
    else if storageMissing then "shiba-storage-missing"
    else if storageFallback then "shiba-storage-fallback"
    else if wlanMsiPreflight then "shiba-wlan-msi-preflight"
    else if wlanAttach then "shiba-wlan-attach"
    else if wlanSlab then "shiba-wlan-slab"
    else if wlanFreezer then "shiba-wlan-freezer"
    else if wlanAwake then "shiba-wlan-awake"
    else if wlanClient then "shiba-wlan-client"
    else if wlanTransport then "shiba-wlan-transport"
    else if wlanHost then "shiba-wlan-host"
    else if wlanReleaseTest then "shiba-wlan-release-test"
    else if wlanRetainTest then "shiba-wlan-retain-test"
    else if wlanPhyTest then "shiba-wlan-phy-test"
    else if gauge then "shiba-gauge"
    else if sideKeys then "shiba-side-keys"
    else if developmentRoot then "shiba-development-root"
    else if storageFollow then "shiba-storage-follow"
    else if storageGenerate then "shiba-storage-generate"
    else if storageReady then "shiba-storage-ready"
    else if geometryTest then "shiba-ufs-geometry"
    else if readyTest then "shiba-ufs-ready"
    else if reconnect then "shiba-usb-reconnect"
    else if keymintTest then "shiba-keymint-test"
    else if keymint then "shiba-keymint-probe" else "shiba-handheld-v4";
  # Stable carries the board series. Keep the BCM4398 integration patch.
  patches = if inTree then old.patches else old.patches ++ [ ../patches/shiba-v4-handheld.patch ]
    ++ (if usb then [ ../patches/shiba-usb-reconnect.patch ] else [ ])
    ++ (if geometryTest then [ ../patches/shiba-ufs-geometry.patch ] else [ ])
    ++ (if readyTest then [
      ../patches/shiba-ufs-ready.patch
      ../patches/shiba-ufs-owner.patch
      ../patches/shiba-ufs-upiu.patch
    ] else [ ])
    ++ (if maintenance then [ ../patches/shiba-slot-confirm.patch ../patches/shiba-slot-return.patch ] else [ ])
    ++ (if trusty then [ ../patches/shiba-trusty-keymint.patch ] else [ ])
    ++ (if storageProbe then [ ../patches/shiba-storage-probe.patch ] else [ ])
    ++ (if reader then [ ../patches/shiba-storage-first.patch ] else [ ])
    ++ (if counter then [ ../patches/shiba-storage-counter.patch ] else [ ])
    ++ (if third then [ ../patches/shiba-storage-third.patch ] else [ ])
    ++ (if last then [ ../patches/shiba-storage-last.patch ] else [ ])
    ++ (if pair then [ ../patches/shiba-storage-pair.patch ] else [ ])
    ++ (if walk then [ ../patches/shiba-storage-walk.patch ] else [ ])
    ++ (if opened then [ ../patches/shiba-storage-open.patch ] else [ ])
    ++ (if missing then [ ../patches/shiba-storage-missing.patch ] else [ ])
    ++ (if fallback then [ ../patches/shiba-storage-fallback.patch ] else [ ])
    ++ (if fallback then [ ../patches/shiba-storage-command.patch ] else [ ])
    ++ (if ready then [ ../patches/shiba-storage-ready.patch ] else [ ])
    # Reuse the conditional IPC filter structure; SHIBA_KEYMINT_TEST stays off.
    ++ (if generate then [
      ../patches/shiba-keymint-test.patch
      ../patches/shiba-storage-generate.patch
    ] else [ ])
    ++ (if storageFollow then [
      ../patches/shiba-storage-follow.patch
      ../patches/shiba-storage-next.patch
      ../patches/shiba-storage-sequence.patch
      ../patches/shiba-storage-crypt.patch
      ../patches/shiba-storage-luks.patch
    ] else [ ])
    ++ (if developmentRoot then [
      ../patches/shiba-development-unlock.patch
      ../patches/shiba-bootloader-reboot.patch
      ../patches/shiba-wlan-pcie-snapshot.patch
      ../patches/shiba-wlan-clocks.patch
      ../patches/shiba-wlan-elbi.patch
      ../patches/shiba-wlan-perst.patch
    ] else [ ])
    ++ (if gauge || autoGauge then [ ../patches/shiba-gauge.patch ] else [ ])
    ++ (if autoGauge then [ ../patches/shiba-gauge-auto.patch ] else [ ])
    ++ (if wlanPhyTest then [
      ../patches/shiba-wlan-phy.patch
      ../patches/shiba-wlan-pll.patch
      ../patches/shiba-wlan-phy-state.patch
      ../patches/shiba-wlan-phy-lock.patch
      ../patches/shiba-wlan-pll-cycle.patch
      ../patches/shiba-wlan-level.patch
      ../patches/shiba-wlan-level-pll.patch
      ../patches/shiba-wlan-input.patch
      ../patches/shiba-wlan-gate.patch
      ../patches/shiba-wlan-setup.patch
      ../patches/shiba-wlan-reset.patch
      ../patches/shiba-wlan-pma.patch
      ../patches/shiba-wlan-pma-udbg.patch
      ../patches/shiba-wlan-pma-clear.patch
      ../patches/shiba-wlan-pma-after.patch
      ../patches/shiba-wlan-pma-level.patch
      ../patches/shiba-wlan-pma-cleanup.patch
      ../patches/shiba-wlan-pma-cal-cleanup.patch
      ../patches/shiba-wlan-pma-settings.patch
      ../patches/shiba-wlan-pma-cycle.patch
      ../patches/shiba-wlan-pma-gating.patch
      ../patches/shiba-wlan-dbi-cap.patch
      ../patches/shiba-wlan-dbi-eq.patch
      ../patches/shiba-wlan-cal-eq.patch
      ../patches/shiba-wlan-eq-cycle.patch
      ../patches/shiba-wlan-sequence.patch
      ../patches/shiba-wlan-power.patch
      ../patches/shiba-wlan-clkreq.patch
      ../patches/shiba-wlan-powered-source.patch
      ../patches/shiba-wlan-powered-reset.patch
      ../patches/shiba-wlan-powered-sequence.patch
      ../patches/shiba-wlan-retain.patch
      ../patches/shiba-wlan-retain-udbg.patch
    ] else [ ])
    ++ (if wlanReleaseTest then [
      ../patches/shiba-wlan-release.patch
      ../patches/shiba-wlan-release-sample.patch
      ../patches/shiba-wlan-mode.patch
      ../patches/shiba-wlan-mode-readback.patch
      ../patches/shiba-wlan-linkdown.patch
      ../patches/shiba-wlan-pending.patch
      ../patches/shiba-wlan-qch.patch
      ../patches/shiba-wlan-mnak.patch
      ../patches/shiba-wlan-root-port.patch
      ../patches/shiba-wlan-port-cal.patch
      ../patches/shiba-wlan-port-timing.patch
      ../patches/shiba-wlan-link-state.patch
      ../patches/shiba-wlan-bridge.patch
      ../patches/shiba-wlan-train.patch
      ../patches/shiba-wlan-cfg0.patch
      ../patches/shiba-wlan-header.patch
      ../patches/shiba-wlan-inventory.patch
      ../patches/shiba-wlan-caps.patch
      ../patches/shiba-wlan-bars.patch
      ../patches/shiba-wlan-windows.patch
      ../patches/shiba-wlan-atu-stage.patch
      ../patches/shiba-wlan-atu-toggle.patch
      ../patches/shiba-wlan-bridge-mem.patch
      ../patches/shiba-wlan-assign.patch
      ../patches/shiba-wlan-layout.patch
      ../patches/shiba-wlan-decode.patch
      ../patches/shiba-wlan-selector.patch
      ../patches/shiba-wlan-page.patch
      ../patches/shiba-wlan-chipid.patch
      ../patches/shiba-wlan-erom.patch
      ../patches/shiba-wlan-oobr.patch
      ../patches/shiba-wlan-coreinfo.patch
      ../patches/shiba-wlan-erom1.patch
      ../patches/shiba-wlan-routers.patch
      ../patches/shiba-wlan-erom2.patch
      ../patches/shiba-wlan-erom2-cores.patch
      ../patches/shiba-wlan-rom.patch
      ../patches/shiba-wlan-extcfg.patch
      ../patches/shiba-wlan-extcaps.patch
      ../patches/shiba-wlan-rom-size.patch
      ../patches/shiba-wlan-pcie-ctl.patch
      ../patches/shiba-wlan-pci-read.patch
      ../patches/shiba-wlan-bridge-size.patch
      ../patches/shiba-wlan-pci-class.patch
      ../patches/shiba-wlan-bridge-serr.patch
      ../patches/shiba-wlan-endpoint-rcb.patch
      ../patches/shiba-wlan-pmcsr.patch
      ../patches/shiba-wlan-pme.patch
      ../patches/shiba-wlan-msi-caps.patch
      ../patches/shiba-wlan-pci-discovery.patch
      ../patches/shiba-wlan-root-extcfg.patch
      ../patches/shiba-wlan-rrs.patch
      ../patches/shiba-wlan-rrs-test.patch
      ../patches/shiba-wlan-root-intx.patch
      ../patches/shiba-wlan-ep-intx.patch
      ../patches/shiba-wlan-clock-pair.patch
      ../patches/shiba-wlan-retrain.patch
      ../patches/shiba-wlan-l1ss.patch
      ../patches/shiba-wlan-pci-ext.patch
      ../patches/shiba-wlan-pci-vc.patch
      ../patches/shiba-wlan-root-setup.patch
      ../patches/shiba-wlan-root-scan.patch
      ../patches/shiba-wlan-ep-scan.patch
      ../patches/shiba-wlan-live-scan.patch
      ../patches/shiba-wlan-claim.patch
      ../patches/shiba-wlan-match.patch
      ../patches/shiba-wlan-owned-layout.patch
      ../patches/shiba-wlan-owned-decode.patch
      ../patches/shiba-wlan-owned-chipid.patch
      ../patches/shiba-wlan-live-config.patch
    ] else [ ])
    ++ (if wlanHost then [ ../patches/shiba-wlan-host.patch ] else [ ])
    ++ (if wlanTransport || wlanClient then [ ../patches/shiba-wlan-transport.patch ] else [ ])
    ++ (if wlanMsiPreflight then [ ../patches/shiba-wlan-msi-preflight.patch ] else [ ])
    ++ (if wlanClient then [ ../patches/shiba-wlan-client.patch ] else [ ])
    ++ (if wlanAwake then [ ../patches/shiba-wlan-awake.patch ] else [ ])
    ++ (if wlanFreezer then [
      ../patches/shiba-wlan-freezer.patch
      ../patches/shiba-ufs-freezer.patch
      ../patches/shiba-ufs-queues.patch
      ../patches/shiba-ufs-quiesce.patch
      ../patches/shiba-ufs-retained-base.patch
      ../patches/shiba-ufs-retained.patch
      ../patches/shiba-ufs-wlun.patch
    ] else [ ])
    ++ (if wlanFreezer && !wlanSlab then [ ../patches/shiba-skb-path.patch ] else [ ])
    ++ (if keymintTest then [
      ../patches/shiba-keymint-test.patch
      ../patches/shiba-keymint-log.patch
      ../patches/shiba-keymint-ipc.patch
      ../patches/shiba-keymint-ring.patch
    ] else [ ]);
  NIX_NO_SELF_RPATH = "1";
  makeFlags = old.makeFlags ++ [ "CFLAGS_shiba-stock-simplefb.o=-Werror" ]
    ++ (if developmentRoot then [
      "CFLAGS_shiba-wlan-pcie-snapshot.o=-Werror"
      "CFLAGS_clk-shiba-peric1.o=-Werror"
      "CFLAGS_pinctrl-samsung.o=-Werror"
    ] else [ ])
    ++ (if wlanPhyTest then [ "CFLAGS_gs101-pmu.o=-Werror" ] else [ ])
    ++ (if usb then [ "CFLAGS_shiba-tcpm.o=-Werror" ] else [ ])
    ++ (if readyTest || geometryTest || reader then [ "CFLAGS_ufshcd.o=-Werror" ] else [ ])
    ++ (if reader then [ "CFLAGS_ufs-sysfs.o=-Werror" "CFLAGS_shiba-storage.o=-Werror"
      "CFLAGS_shiba-rpmb-read.o=-Werror" "CFLAGS_shiba-rpmb-ufs.o=-Werror" ] else [ ])
    ++ (if maintenance then [ "CFLAGS_sd-shiba-confirm.o=-Werror" ] else [ ]);
  postConfigure = old.postConfigure + ''
    # old.postConfigure has checked the entire original handheld profile.
    cp ${initialRamdisk}/initrd usr/shiba-handheld.cpio.xz
    bash scripts/config --set-str INITRAMFS_SOURCE usr/shiba-handheld.cpio.xz \
      --enable INITRAMFS_COMPRESSION_XZ --enable INITRAMFS_FORCE \
      --set-str CMDLINE rdinit=/init --enable CMDLINE_EXTEND \
      --enable SHIBA_STOCK_SIMPLEFB
    ${if maintenance then "bash scripts/config --enable SHIBA_SLOT_CONFIRM" else ""}
    ${if usb then "bash scripts/config --enable TYPEC --enable TYPEC_TCPM --enable TYPEC_TCPCI --enable SHIBA_USB_RECONNECT" else ""}
    ${if geometryTest then "bash scripts/config --enable SHIBA_UFS_GEOMETRY_TEST" else ""}
    ${if readyTest then "bash scripts/config --enable SHIBA_UFS_READY_TEST" else ""}
    ${if trusty then "bash scripts/config --enable VIRTUALIZATION --enable KVM --enable SHIBA_TRUSTY_TRANSPORT" else ""}
    ${if storageProbe then "bash scripts/config --enable SHIBA_STORAGE_PROBE" else ""}
    ${if reader then "bash scripts/config --enable SHIBA_UFS_TRUSTY_READ --enable SHIBA_STORAGE_FIRST_TEST" else ""}
    ${if counter then "bash scripts/config --enable SHIBA_STORAGE_COUNTER_TEST" else ""}
    ${if third then "bash scripts/config --enable SHIBA_STORAGE_THIRD_TEST" else ""}
    ${if last then "bash scripts/config --enable SHIBA_STORAGE_LAST_TEST" else ""}
    ${if pair then "bash scripts/config --enable SHIBA_STORAGE_PAIR_TEST" else ""}
    ${if walk then "bash scripts/config --enable SHIBA_STORAGE_WALK_TEST" else ""}
    ${if opened then "bash scripts/config --enable SHIBA_STORAGE_OPEN_TEST" else ""}
    ${if missing then "bash scripts/config --enable SHIBA_STORAGE_MISSING_TEST" else ""}
    ${if fallback then "bash scripts/config --enable SHIBA_STORAGE_FALLBACK_TEST" else ""}
    ${if ready then "bash scripts/config --enable SHIBA_STORAGE_READY_TEST" else ""}
    ${if generate then "bash scripts/config --enable SHIBA_STORAGE_GENERATE_TEST" else ""}
    ${if storageFollow then "bash scripts/config --enable SHIBA_STORAGE_FOLLOW_TEST" else ""}
    ${if developmentRoot then "bash scripts/config --enable SHIBA_DEVELOPMENT_UNLOCK --enable SYSCON_REBOOT_MODE --enable SHIBA_BOOTLOADER_REBOOT" else ""}
    ${if developmentRoot then "bash scripts/config --enable PCI --enable PCI_MSI --disable USB_PCI --disable VGA_ARB --disable PCIEPORTBUS --disable VIRTIO_PCI --disable PCI_HOST_GENERIC --enable SHIBA_WLAN_PCIE_SNAPSHOT" else ""}
    ${if gauge || autoGauge then "bash scripts/config --enable BATTERY_MAX17042 --enable SHIBA_MAX77759_GAUGE" else ""}
    ${if autoGauge then "bash scripts/config --enable SHIBA_MAX77759_AUTO" else ""}
    ${if sideKeys then "bash scripts/config --enable INPUT_KEYBOARD --enable KEYBOARD_GPIO --disable KEYBOARD_ATKBD" else ""}
    ${if wlanPhyTest then "bash scripts/config --enable SHIBA_WLAN_PHY_TEST" + (if wlanRetainTest then " --enable SHIBA_WLAN_RETAIN_TEST" else "") else ""}
    ${if wlanReleaseTest then "bash scripts/config --enable SHIBA_WLAN_RELEASE_TEST" else ""}
    ${if wlanHost then "bash scripts/config --enable SHIBA_WLAN_HOST" else ""}
    ${if wlanTransport then "bash scripts/config --enable SHIBA_WLAN_MSI --enable SHIBA_WLAN_DMA_PREFLIGHT" else ""}
    ${if wlanMsiPreflight then "bash scripts/config --enable SHIBA_WLAN_MSI_PREFLIGHT" else ""}
    ${if wlanAwake then "bash scripts/config --enable SHIBA_WLAN_AWAKE_TEST" else ""}
    ${if wlanFreezer then "bash scripts/config --enable SHIBA_WLAN_FREEZER_TEST" else ""}
    ${if wlanSlab then ''
      bash scripts/config --enable SLUB_DEBUG --disable SLUB_DEBUG_ON \
        --set-str CMDLINE 'rdinit=/init slab_debug=F,kmalloc-2k'
    '' else ""}
    ${if wlanAttach then "bash scripts/config --enable SHIBA_WLAN_CLIENT_PREFLIGHT" else ""}
    ${if wlanClient then ''
      bash scripts/config --enable SHIBA_WLAN_MSI --disable SHIBA_WLAN_DMA_PREFLIGHT \
        --enable PACKET --enable WIRELESS --enable WLAN --enable WLAN_VENDOR_BROADCOM \
        --enable FW_LOADER --enable CFG80211 --enable CFG80211_REQUIRE_SIGNED_REGDB \
        --enable CFG80211_USE_KERNEL_REGDB_KEYS --disable CFG80211_CRDA_SUPPORT \
        --disable BRCMFMAC --disable BRCMSMAC \
        --enable SHIBA_BCM4398 --enable SHIBA_WLAN_CLIENT
      for vendor in ADMTEK ATH ATMEL INTEL INTERSIL MARVELL MEDIATEK MICROCHIP MORSEMICRO \
                    NXP PURELIFI RALINK REALTEK RSI SILABS ST TI ZYDAS QUANTENNA; do
        bash scripts/config --disable "WLAN_VENDOR_$vendor"
      done
    '' else ""}
    ${if keymintTest then "bash scripts/config --enable SHIBA_KEYMINT_TEST" else ""}
    make "''${kernelMakeFlags[@]}" olddefconfig
    python3 ${../pkgs/kernel-handheld/verify-embedded.py} normalized.config .config ${if maintenance then "--maintenance" else if keymint then "--keymint" else if keymintTest then "--keymint-test" else if storageProbe then "--storage-probe" else if storageFirst then "--storage-first" else if storageCounter then "--storage-counter" else if storageThird then "--storage-third" else if storageLast then "--storage-last" else if storagePair then "--storage-pair" else if storageWalk then "--storage-walk" else if storageOpen then "--storage-open" else if storageMissing then "--storage-missing" else if storageFallback then "--storage-fallback" else if storageReady then "--storage-ready" else if storageGenerate then "--storage-generate" else if wlanMsiPreflight then "--wlan-msi-preflight" else if wlanAttach then "--wlan-attach" else if wlanSlab then "--wlan-slab" else if wlanFreezer then "--wlan-freezer" else if wlanAwake then "--wlan-awake" else if wlanClient then "--wlan-client" else if wlanTransport then "--wlan-transport" else if wlanHost then "--wlan-host" else if wlanReleaseTest then "--wlan-release-test" else if wlanRetainTest then "--wlan-retain-test" else if wlanPhyTest then "--wlan-phy-test" else if gauge then "--gauge" else if sideKeys then "--side-keys" else if developmentRoot then "--development-root" else if storageFollow then "--storage-follow" else if readyTest then "--ufs-ready" else if geometryTest then "--ufs-geometry" else if reconnect then "--reconnect" else ""}
  '';
  installPhase = old.installPhase + ''
    ${if wlanClient then ''
      for sym in dhd_module_init shiba_activate dhdpcie_pci_probe wl_cfg80211_ops nci_scan \
                 shiba_host_probe shiba_wlan_msi_irq; do
        grep -Eq " [a-zA-Z] $sym(\..*)?$" System.map
      done
    '' else ""}
    cmp usr/shiba-handheld.cpio.xz usr/initramfs_inc_data
    cp normalized.config "$out/base.config"
    sha256sum "$out/Image" | cut -d' ' -f1 > "$out/Image.sha256"
  '';
})
