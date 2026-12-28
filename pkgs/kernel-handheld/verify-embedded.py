# SPDX-License-Identifier: GPL-2.0-only
"""Constrain the v4 experiment to the qualified profile plus embedding and display."""
import hashlib
from pathlib import Path
import sys


BASE_CONFIG = "7668b34f605df2bd527f2bdd4152fcb952eaaa9a4af1bc339d38be4ccc426814"
STABLE_CONFIG = "e06fc8f4528f2c0468207c3c3318cbfb3f045e62d4feb61d944e186cacc4404b"


def enabled(raw):
    return dict(line.split("=", 1) for line in raw.decode().splitlines()
                if line.startswith("CONFIG_"))


def verify(base, embedded, *, maintenance=False, keymint=False, keymint_test=False, reconnect=False,
           ufs_ready=False, ufs_geometry=False, storage_probe=False, storage_first=False, storage_counter=False, storage_third=False, storage_last=False, storage_pair=False, storage_walk=False, storage_open=False, storage_missing=False, storage_fallback=False, storage_ready=False, storage_generate=False, storage_follow=False, development_root=False, side_keys=False, gauge=False, wlan_phy_test=False, wlan_retain_test=False, wlan_release_test=False, wlan_host=False, wlan_transport=False, wlan_client=False,
           wlan_attach=False, wlan_msi_preflight=False, wlan_awake=False, wlan_freezer=False, wlan_slab=False):
    if sum((maintenance, keymint, keymint_test, reconnect, ufs_ready, ufs_geometry, storage_probe, storage_first, storage_counter, storage_third, storage_last, storage_pair, storage_walk, storage_open, storage_missing, storage_fallback, storage_ready, storage_generate, storage_follow)) > 1:
        raise ValueError("Separate maintenance, USB reconnect, UFS and KeyMint profiles required")
    baseline = hashlib.sha256(base).hexdigest()
    if baseline == STABLE_CONFIG:
        if not (wlan_client and development_root) or wlan_attach or wlan_awake:
            raise ValueError("Stable handheld requires the ordinary Wi-Fi client")
    elif baseline != BASE_CONFIG:
        raise ValueError("Unexpected handheld base config")
    expected = enabled(base)
    expected.update(
        CONFIG_CMDLINE='"rdinit=/init"',
        CONFIG_CMDLINE_EXTEND="y",
        CONFIG_INITRAMFS_SOURCE='"usr/shiba-handheld.cpio.xz"',
        CONFIG_INITRAMFS_ROOT_UID="0",
        CONFIG_INITRAMFS_ROOT_GID="0",
        CONFIG_INITRAMFS_COMPRESSION_XZ="y",
        CONFIG_INITRAMFS_FORCE="y",
        CONFIG_SHIBA_STOCK_SIMPLEFB="y",
    )
    if maintenance:
        expected["CONFIG_SHIBA_SLOT_CONFIRM"] = "y"
    if ufs_ready:
        expected["CONFIG_SHIBA_UFS_READY_TEST"] = "y"
    if ufs_geometry:
        expected["CONFIG_SHIBA_UFS_GEOMETRY_TEST"] = "y"
    auto_gauge = development_root and not (gauge or side_keys or wlan_phy_test)
    if auto_gauge:
        expected["CONFIG_SHIBA_MAX77759_AUTO"] = "y"
    if gauge or auto_gauge:
        if not development_root or side_keys or wlan_phy_test:
            raise ValueError("Unexpected v4 settings for battery gauge")
        expected.update(CONFIG_BATTERY_MAX17042="y", CONFIG_SHIBA_MAX77759_GAUGE="y")
    if side_keys:
        if not development_root or wlan_phy_test:
            raise ValueError("Unexpected v4 settings for side keys")
        expected.update(CONFIG_INPUT_KEYBOARD="y", CONFIG_KEYBOARD_GPIO="y")
    if wlan_msi_preflight:
        if not wlan_transport:
            raise ValueError("Unexpected v4 settings for WLAN MSI preflight")
        expected["CONFIG_SHIBA_WLAN_MSI_PREFLIGHT"] = "y"
    if wlan_attach:
        if not wlan_client:
            raise ValueError("Unexpected v4 settings for WLAN attach")
        expected["CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT"] = "y"
    if wlan_slab:
        if not wlan_freezer:
            raise ValueError("WLAN slab checks require the freezer test")
        expected.update(CONFIG_SLUB_DEBUG="y", CONFIG_STACKDEPOT="y", CONFIG_STACKTRACE="y",
                        CONFIG_STACKDEPOT_MAX_FRAMES="64",
                        CONFIG_CMDLINE='"rdinit=/init slab_debug=F,kmalloc-2k"')
    if wlan_freezer:
        if not wlan_awake:
            raise ValueError("Unexpected v4 settings for WLAN freezer test")
        expected.update(CONFIG_FREEZER="y", CONFIG_SHIBA_WLAN_FREEZER_TEST="y")
    if wlan_awake:
        if not wlan_client or wlan_attach:
            raise ValueError("Unexpected v4 settings for WLAN awake restart")
        expected["CONFIG_SHIBA_WLAN_AWAKE_TEST"] = "y"
    if wlan_transport or wlan_client:
        if not wlan_host or (wlan_transport and wlan_client):
            raise ValueError("Unexpected v4 settings for WLAN transport")
        expected.update(CONFIG_SHIBA_WLAN_MSI="y", CONFIG_PCIE_DW="y",
                        CONFIG_PCIE_DW_HOST="y", CONFIG_PCI_HOST_COMMON="y",
                        CONFIG_PCI_ECAM="y")
    if wlan_transport:
        expected["CONFIG_SHIBA_WLAN_DMA_PREFLIGHT"] = "y"
    if wlan_client:
        # The full client uses signed regulatory data and external firmware.
        wireless = """
            SHIBA_WLAN_CLIENT SHIBA_BCM4398 WLAN WLAN_VENDOR_BROADCOM
            PACKET WIRELESS FW_LOADER RTC_LIB CFG80211 CFG80211_DEFAULT_PS
            CFG80211_REQUIRE_SIGNED_REGDB CFG80211_USE_KERNEL_REGDB_KEYS
            SYSTEM_DATA_VERIFICATION SYSTEM_TRUSTED_KEYRING ASN1
            ASYMMETRIC_KEY_TYPE ASYMMETRIC_PUBLIC_KEY_SUBTYPE
            X509_CERTIFICATE_PARSER PKCS7_MESSAGE_PARSER OID_REGISTRY
            CRYPTO_SIG CRYPTO_SIG2 CRYPTO_AKCIPHER CRYPTO_AKCIPHER2
            CRYPTO_RSA CRYPTO_HASH_INFO CLZ_TAB MPILIB
        """
        expected.update(("CONFIG_" + key, "y") for key in wireless.split())
        expected.update(CONFIG_MAC80211_STA_HASH_MAX_SIZE="0",
                        CONFIG_EXTRA_FIRMWARE='""', CONFIG_SYSTEM_TRUSTED_KEYS='""')
    if wlan_host:
        if not wlan_release_test:
            raise ValueError("Unexpected v4 settings for WLAN host")
        expected["CONFIG_SHIBA_WLAN_HOST"] = "y"
    if wlan_release_test:
        if not wlan_retain_test:
            raise ValueError("Unexpected v4 settings for WLAN reset release")
        expected["CONFIG_SHIBA_WLAN_RELEASE_TEST"] = "y"
    if wlan_retain_test:
        if not wlan_phy_test:
            raise ValueError("Unexpected v4 settings for WLAN retention test")
        expected["CONFIG_SHIBA_WLAN_RETAIN_TEST"] = "y"
    if wlan_phy_test:
        if not development_root:
            raise ValueError("Unexpected v4 settings for WLAN PHY test")
        expected["CONFIG_SHIBA_WLAN_PHY_TEST"] = "y"
    if development_root:
        if not storage_follow:
            raise ValueError("Unexpected v4 settings for development root")
        expected["CONFIG_SHIBA_DEVELOPMENT_UNLOCK"] = "y"
        expected["CONFIG_SHIBA_BOOTLOADER_REBOOT"] = "y"
        expected["CONFIG_SYSCON_REBOOT_MODE"] = "y"
        expected["CONFIG_REBOOT_MODE"] = "y"
        # PCI core and the read-only channel 1 check. No PCI host driver.
        del expected["CONFIG_NO_IOPORT_MAP"]
        pci = """
            PCI PCI_DOMAINS PCI_DOMAINS_GENERIC PCI_SYSCALL PCIEASPM
            PCIEASPM_DEFAULT PCI_MSI PCI_QUIRKS PCI_LABEL ARM_GIC_V2M
            HAS_IOPORT_MAP SHIBA_WLAN_PCIE_SNAPSHOT
        """
        expected.update(("CONFIG_" + name, "y") for name in pci.split())
    if storage_follow:
        expected["CONFIG_SHIBA_STORAGE_FOLLOW_TEST"] = "y"
    if storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_GENERATE_TEST"] = "y"
    if storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_READY_TEST"] = "y"
    if storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_FALLBACK_TEST"] = "y"
    if storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_MISSING_TEST"] = "y"
    if storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_OPEN_TEST"] = "y"
    if storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_WALK_TEST"] = "y"
    if storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_PAIR_TEST"] = "y"
    if storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_LAST_TEST"] = "y"
    if storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_THIRD_TEST"] = "y"
    if storage_counter or storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_COUNTER_TEST"] = "y"
    if storage_first or storage_counter or storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        expected["CONFIG_SHIBA_STORAGE_FIRST_TEST"] = "y"
        expected["CONFIG_SHIBA_UFS_TRUSTY_READ"] = "y"
    if storage_probe:
        expected["CONFIG_SHIBA_STORAGE_PROBE"] = "y"
    if reconnect or ufs_ready or ufs_geometry or storage_probe or storage_first or storage_counter or storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        for option in ("TYPEC", "TYPEC_TCPM", "TYPEC_TCPCI", "USB_ROLE_SWITCH", "SHIBA_USB_RECONNECT"):
            expected["CONFIG_" + option] = "y"
    if keymint_test:
        expected["CONFIG_SHIBA_KEYMINT_TEST"] = "y"
    if keymint or keymint_test or storage_probe or storage_first or storage_counter or storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow:
        # Complete delta selected by KVM and the diagnostic transport.
        options = """
            KVM_COMMON HAVE_KVM_IRQCHIP HAVE_KVM_IRQ_ROUTING HAVE_KVM_DIRTY_RING
            HAVE_KVM_DIRTY_RING_ACQ_REL NEED_KVM_DIRTY_RING_WITH_BITMAP KVM_MMIO
            HAVE_KVM_MSI HAVE_KVM_READONLY_MEM HAVE_KVM_CPU_RELAX_INTERCEPT KVM_VFIO
            KVM_GENERIC_DIRTYLOG_READ_PROTECT HAVE_KVM_IRQ_BYPASS
            HAVE_KVM_VCPU_RUN_PID_CHANGE VIRT_XFER_TO_GUEST_WORK
            KVM_GENERIC_HARDWARE_ENABLING KVM_GUEST_MEMFD VIRTUALIZATION KVM
            ARCH_HAS_DMA_OPS PREEMPT_NOTIFIERS MMU_NOTIFIER IRQ_BYPASS_MANAGER
            VIRTIO_ANCHOR VIRTIO SHIBA_TRUSTY_TRANSPORT INTERVAL_TREE XARRAY_MULTI
            DMA_OPS_HELPERS SCHED_INFO
        """
        expected.update(("CONFIG_" + name, "y") for name in options.split())
    actual = enabled(embedded)
    if actual != expected:
        raise ValueError("Unexpected v4 settings: " + str(sorted(actual.items() ^ expected.items())))


if __name__ == "__main__":
    if sys.argv[3:] not in ([], ["--maintenance"], ["--keymint"], ["--keymint-test"], ["--reconnect"],
                            ["--ufs-ready"], ["--ufs-geometry"], ["--storage-probe"], ["--storage-first"], ["--storage-counter"], ["--storage-third"], ["--storage-last"], ["--storage-pair"], ["--storage-walk"], ["--storage-open"], ["--storage-missing"], ["--storage-fallback"], ["--storage-ready"], ["--storage-generate"], ["--storage-follow"], ["--development-root"], ["--gauge"], ["--side-keys"], ["--wlan-phy-test"], ["--wlan-retain-test"], ["--wlan-release-test"], ["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]):
        raise ValueError("Unexpected profile")
    verify(*(Path(path).read_bytes() for path in sys.argv[1:3]),
           maintenance=sys.argv[3:] == ["--maintenance"], keymint=sys.argv[3:] == ["--keymint"],
           keymint_test=sys.argv[3:] == ["--keymint-test"], reconnect=sys.argv[3:] == ["--reconnect"],
           ufs_ready=sys.argv[3:] == ["--ufs-ready"], ufs_geometry=sys.argv[3:] == ["--ufs-geometry"],
           storage_probe=sys.argv[3:] == ["--storage-probe"], storage_first=sys.argv[3:] == ["--storage-first"],
           storage_counter=sys.argv[3:] == ["--storage-counter"],
           storage_third=sys.argv[3:] == ["--storage-third"],
           storage_last=sys.argv[3:] == ["--storage-last"],
           storage_pair=sys.argv[3:] == ["--storage-pair"],
           storage_walk=sys.argv[3:] == ["--storage-walk"],
           storage_open=sys.argv[3:] == ["--storage-open"],
           storage_missing=sys.argv[3:] == ["--storage-missing"],
           storage_fallback=sys.argv[3:] == ["--storage-fallback"],
           storage_ready=sys.argv[3:] == ["--storage-ready"],
           storage_generate=sys.argv[3:] == ["--storage-generate"],
           storage_follow=sys.argv[3:] in (["--storage-follow"], ["--development-root"], ["--gauge"], ["--side-keys"], ["--wlan-phy-test"], ["--wlan-retain-test"], ["--wlan-release-test"], ["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           development_root=sys.argv[3:] in (["--development-root"], ["--gauge"], ["--side-keys"], ["--wlan-phy-test"], ["--wlan-retain-test"], ["--wlan-release-test"], ["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           gauge=sys.argv[3:] == ["--gauge"],
           side_keys=sys.argv[3:] == ["--side-keys"],
           wlan_phy_test=sys.argv[3:] in (["--wlan-phy-test"], ["--wlan-retain-test"], ["--wlan-release-test"], ["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           wlan_retain_test=sys.argv[3:] in (["--wlan-retain-test"], ["--wlan-release-test"], ["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           wlan_release_test=sys.argv[3:] in (["--wlan-release-test"], ["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           wlan_host=sys.argv[3:] in (["--wlan-host"], ["--wlan-transport"], ["--wlan-msi-preflight"], ["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           wlan_transport=sys.argv[3:] in (["--wlan-transport"], ["--wlan-msi-preflight"]),
           wlan_msi_preflight=sys.argv[3:] == ["--wlan-msi-preflight"],
           wlan_client=sys.argv[3:] in (["--wlan-client"], ["--wlan-attach"], ["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           wlan_attach=sys.argv[3:] == ["--wlan-attach"],
           wlan_awake=sys.argv[3:] in (["--wlan-awake"], ["--wlan-freezer"], ["--wlan-slab"]),
           wlan_freezer=sys.argv[3:] in (["--wlan-freezer"], ["--wlan-slab"]),
           wlan_slab=sys.argv[3:] == ["--wlan-slab"])
    print("PASS embedded initramfs and stock-tree display on the handheld profile")
