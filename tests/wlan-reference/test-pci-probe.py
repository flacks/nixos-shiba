# SPDX-License-Identifier: GPL-2.0-only
"""Run the target Linux PCI probe functions against the Shiba headers."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1]).resolve()
pci = kernel / "drivers/pci"
probe = (pci / "probe.c").read_text()
core = (pci / "pci.c").read_text()
access = (pci / "access.c").read_text()
aspm = (pci / "pcie/aspm.c").read_text()
vc = (pci / "vc.c").read_text()
header = (kernel / "include/linux/pci.h").read_text()
ioport = (kernel / "include/linux/ioport.h").read_text()
ids = (kernel / "include/linux/pci_ids.h").read_text()
pci_id = (kernel / "include/linux/device-id/pci.h").read_text()
private = (pci / "pci.h").read_text()
ports = (pci / "pcie/portdrv.c").read_text()
shiba = (kernel / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()


def between(source, start, end):
    assert source.count(start) == 1, start
    i = source.index(start)
    return source[i:source.index(end, i)]


# Refuse to replay an obsolete selection if the kernel changes the calls.
setup = between(probe, "int pci_setup_device(struct pci_dev *dev)", "static void pci_configure_mps(")
bridge = between(setup, "case PCI_HEADER_TYPE_BRIDGE:", "case PCI_HEADER_TYPE_CARDBUS:")
assert re.findall(r"pci_read_(?:bases|bridge_windows)\(.*?\);", bridge) == [
    "pci_read_bases(dev, 2, PCI_ROM_ADDRESS1);",
    "pci_read_bridge_windows(dev);",
]
assert "pci_read_bases(dev, PCI_STD_NUM_BARS, PCI_ROM_ADDRESS);" in setup
assert "pcie_bus_config = PCIE_BUS_DEFAULT;" in core
assert (setup.index("class = pci_class(dev);") < setup.index("dev->class = class >> 8;") <
        setup.index("pci_fixup_device(pci_fixup_early, dev);") < setup.index("case PCI_HEADER_TYPE_BRIDGE:"))

# Read the class through the controller callback. Exercise the static
# port ID table even when the diagnostic kernel omits the port driver.
class_parts = [next(line for line in ids.splitlines() if line.startswith("#define " + name + "\t"))
               for name in ("PCI_CLASS_BRIDGE_PCI_NORMAL", "PCI_CLASS_BRIDGE_PCI_SUBTRACTIVE",
                            "PCI_CLASS_SYSTEM_RCEC")]
class_parts += [
    next(line for line in pci_id.splitlines() if line.startswith("#define PCI_ANY_ID")),
    between(pci_id, "struct pci_device_id {", "/* pci_epf */"),
    between(header, "#define PCI_DEVICE_CLASS(", "\n\n"),
    between(private, "static inline struct pci_device_id pci_id_from_device(", "/* PCI slot sysfs"),
    between(header, "static inline bool pci_is_bridge(", "\n\n"),
    between(ports, "static const struct pci_device_id port_pci_ids[]", "static const struct pci_error_handlers"),
    between(shiba, "static int shiba_pci_read(", "static int shiba_pci_no_write("),
]

# Compile the original function bodies. The C fixture supplies device
# state, config accesses and identity resource translation on the host.
pm = between(core, "void pci_pm_power_up_and_verify_state(", "static unsigned long pci_ea_flags(")
mps = between(core, "int pcie_get_mps(struct pci_dev *dev)", "static enum pci_bus_speed to_pcie_link_speed(")
windows = between(probe, "static u64 pci_size(", "void pci_read_bridge_bases(")
probe_flags = []
if "bridge->fw_sec_busnr = res.start;" in windows:
    probe_flags.append("-DMODEL_FW_BUSNR")
if "pci_set_full_power_state(dev, false);" in pm:
    probe_flags.append("-DMODEL_FULL_POWER")
    pm = (between(core, "static void pci_restore_bars(", "\n}") + "\n}\n" +
          between(core, "static int pci_set_full_power_state(", "\n/**") + pm)
else:
    assert "pci_pm_power_up_and_verify_state(dev);" in pm
if "pcie_update_saved_devctl(dev, PCI_EXP_DEVCTL_PAYLOAD, v);" in mps:
    probe_flags.append("-DMODEL_SAVED_DEVCTL")
    mps = between(core, "static void pcie_update_saved_devctl(", "\n}") + "\n}\n" + mps
flags = ("IO", "MEM", "BUS", "PREFETCH", "READONLY", "SIZEALIGN",
         "MEM_64", "DISABLED", "UNSET", "ROM_ENABLE")
parts = [re.search(r"^#define IORESOURCE_" + flag + r"\s+.*$", ioport, re.M)[0]
         for flag in flags]
parts += [
    between(header, "#define PCI_ERROR_RESPONSE", "#define PCI_POWER_ERROR"),
    between(probe, "static u32 pci_class(", "static void pci_subsystem_ids("),
    windows,
    between(access, "static inline int pcie_cap_version(", "int pcie_capability_clear_and_set_dword("),
    between(header, "static inline int pcie_capability_clear_and_set_word(",
            "static inline int pcie_capability_set_dword("),
    between(header, "static inline int pcie_capability_clear_word(",
            "static inline int pcie_capability_clear_dword("),
    between(header, "static inline struct pci_dev *pcie_find_root_port(",
            "static inline bool pci_dev_is_disconnected("),
    between(probe, "static void pci_imm_ready_init(", "static void pci_init_capabilities("),
    between(core, "void pci_configure_ari(", "static bool pci_acs_flags_enabled("),
    between(core, "static void __pci_pme_active(", "\n/**"),
    between(core, "void pci_update_current_state(", "\n/**"),
    between(core, "int pci_power_up(struct pci_dev *dev)", "\n/**"),
    pm,
    mps,
    between(aspm, "void pci_bridge_reconfigure_ltr(", "/* Recheck latencies"),
    between(probe, "static void pci_configure_mps(", "static void pci_dev3_init("),
    between(probe, "bool pcie_relaxed_ordering_enabled(", "static void pci_release_capabilities("),
]

# Follow both measured lists with the target capability walker.
msi = (pci / "msi/pcidev_msi.c").read_text()
msi_parts = [
    next(line for line in private.splitlines() if line.startswith("#define PCI_FIND_CAP_TTL")),
    between(private, "#define PCI_FIND_NEXT_CAP(", "/* Extended Capability finder"),
    between(core, "static u8 __pci_find_next_cap(", "u8 pci_find_next_capability("),
    between(core, "static u8 __pci_bus_find_cap_start(", "EXPORT_SYMBOL(pci_find_capability);"),
    between(core, "u8 pci_bus_find_capability(", "EXPORT_SYMBOL(pci_bus_find_capability);"),
    msi[msi.index("void pci_msi_init("):],
]

# The release-test kernel has PCI quirks enabled and no SR-IOV.
size_parts = [
    between(header, "#define PCI_ERROR_RESPONSE", "#define PCI_POWER_ERROR"),
    next(line for line in ids.splitlines() if line.startswith("#define PCI_CLASS_BRIDGE_HOST")),
    between(probe, "static bool pci_ext_cfg_is_aliased(", "static u32 pci_class("),
]

# Exercise slot selection, vendor retry handling and single-function setup.
uapi = (kernel / "include/uapi/linux/pci.h").read_text()
scan_parts = [
    next(line for line in ids.splitlines() if line.startswith("#define " + name + "\t"))
    for name in ("PCI_CLASS_NOT_DEFINED", "PCI_CLASS_STORAGE_IDE", "PCI_CLASS_BRIDGE_PCI",
                 "PCI_CLASS_BRIDGE_CARDBUS", "PCI_CLASS_BRIDGE_HOST")
]
scan_parts += [
    next(line for line in uapi.splitlines() if line.startswith("#define PCI_DEVFN(")),
    next(line for line in private.splitlines() if line.startswith("#define PCI_MAX_NR_DEVS")),
    next(line for line in ids.splitlines() if line.startswith("#define PCI_VENDOR_ID_PCI_SIG")),
    between(private, "static inline bool pci_bus_rrs_vendor_id(", "static inline void pci_wakeup_event("),
    between(probe, "static bool pci_bus_wait_rrs(", "EXPORT_SYMBOL(pci_bus_read_dev_vendor_id);"),
    between(probe, "static void pci_enable_rrs_sv(", "static unsigned int pci_scan_child_bus_extend("),
    between(probe, "static void pci_read_irq(", "static void set_pcie_thunderbolt("),
    between(probe, "static bool pci_ext_cfg_is_aliased(", "static u32 pci_class("),
    between(probe, "static void pci_subsystem_ids(", "static void early_dump_pci_device("),
    setup,
    between(probe, "static struct pci_dev *pci_scan_device(", "void pcie_report_downtraining("),
    between(probe, "struct pci_dev *pci_scan_single_device(", "EXPORT_SYMBOL(pci_scan_single_device);"),
    between(probe, "static int next_fn(", "EXPORT_SYMBOL(pci_scan_slot);"),
]

# Stop ASPM capability initialization immediately after the common-clock
# helper. The rest of the latency and L1 substate policy stays out of scope.
clock_wait = [
    next(line for line in private.splitlines() if line.startswith("#define PCIE_LINK_RETRAIN_TIMEOUT_MS")),
    between(core, "static int pcie_wait_for_link_status(", "\n/**"),
]
clock_parts = [
    next(line for line in uapi.splitlines() if line.startswith("#define PCI_FUNC(")),
    between(core, "int pcie_retrain_link(", "\n/**"),
    between(aspm, "static int pcie_aspm_sanity_check(", "static struct pcie_link_state *alloc_pcie_link_state("),
    between(aspm, "static bool aspm_support_enabled =", "\n"),
    between(aspm, "static int __init pcie_aspm_disable(", "\n__setup("),
    between(aspm, "void pcie_no_aspm(", "\nbool pcie_aspm_support_enabled("),
    # Stop before link allocation. The common-clock fixture supplies the
    # topology and link directly when the global check permits setup.
    between(aspm, "void pcie_aspm_init_link_state(", "\tif (pdev->link_state)")
    .replace("pcie_aspm_init_link_state(", "test_link_gate(")
    + "    (void)link; assert(!blacklist); passed_gate++;\n}",
    between(aspm, "static void pcie_aspm_configure_common_clock(", "/* Convert L0s latency"),
    between(aspm, "static void pcie_aspm_cap_init(", "pcie_aspm_configure_common_clock(link);")
    + "pcie_aspm_configure_common_clock(link);\n"
      "    (void)fn; (void)linkbus; (void)parent_lnkctl; (void)child_lnkctl;\n}",
]


# Replay measured L1.2 timing inputs separately from clock setup.
# The Pixel reported these values in L0 before a retrain request.
l1ss_parts = [
    between(header, "#define PCIE_LINK_STATE_L1_1\t", "#define PCIE_LINK_STATE_CLKPM"),
    between(aspm, "#define PCIE_LINK_STATE_L1_2_MASK", "#define PCIE_LINK_STATE_L1SS"),
    between(access, "void pci_clear_and_set_config_dword(", "EXPORT_SYMBOL(pci_clear_and_set_config_dword)"),
    between(aspm, "static u32 calc_l12_pwron(", "\n/**"),
    between(aspm, "static void encode_l12_threshold(", "static void pcie_aspm_check_latency("),
    between(aspm, "static void aspm_calc_l12_info(", "#define FLAG("),
]


# Device registration sizes Virtual Channel save buffers before a driver
# binds. Exercise the real sizing code without any save or restore access.
init = between(probe, "static void pci_init_capabilities(", "pcie_report_downtraining(dev);")
assert (init.index("pci_allocate_cap_save_buffers(dev);") < init.index("pci_imm_ready_init(dev);")
        < init.index("pci_pm_init(dev);") < init.index("pci_configure_ari(dev);"))
assert "pci_allocate_vc_save_buffers(dev);" in between(
    core, "void pci_allocate_cap_save_buffers(", "void pci_free_cap_save_buffers(")
vc_parts = [
    between(vc, "static int pci_vc_do_save_buffer(", "/**\n * pci_save_vc_state"),
    between(vc, "void pci_allocate_vc_save_buffers(", "\n}") + "\n}",
    between(core, "#define PCI_EXP_SAVE_REGS", "\n"),
    between(core, "static int _pci_add_cap_save_buffer(", "void pci_free_cap_save_buffers("),
]


# Exercise the real resource tree and PCI claim/release side effects.
# The model supplies the buses, parent lookup, locking stubs and conflicts.
resources = (kernel / "kernel/resource.c").read_text()
setup_res = (pci / "setup-res.c").read_text()
claim_parts = [
    between(shiba, "struct shiba_route {", "\n};") + "\n};",
    between(ioport, "struct resource {", "\n};") + "\n};",
    *[re.search(r"^#define IORESOURCE_" + flag + r"\s+.*$", ioport, re.M)[0]
      for flag in ("MEM", "MEM_64", "TYPE_BITS", "SIZEALIGN", "BUSY", "EXCLUSIVE",
                   "PREFETCH", "UNSET", "DISABLED", "WINDOW", "ROM_SHADOW")],
    between(header, "/* For PCI devices, the region numbers", "\n};") + "\n};",
    between(header, "#define pci_resource_n(", "\n\n"),
    between(ioport, "static inline resource_size_t resource_size(", "static inline unsigned long resource_ext_type("),
    between(ioport, "static inline bool __resource_contains_unbound(", "/* True if any part"),
    between(resources, "static struct resource * __request_resource(", "static void __release_child_resources("),
]
claim_core = [
    between(setup_res, "int pci_claim_resource(", "EXPORT_SYMBOL(pci_claim_resource);"),
    between(setup_res, "int pci_release_resource(", "EXPORT_SYMBOL(pci_release_resource);"),
]

# Exercise the BAR, bridge, ATU, command and page cycles inside the claims.
assignment = [
    between(shiba, "#define SHIBA_ATU_LAST_CTRL", "\n"),
    between(shiba, "#define SHIBA_APP_LTSSM_ENABLE", "\n"),
    between(shiba, "#define SHIBA_CFG_BASE\t", "static int shiba_cfg_guard("),
    between(shiba, "#define SHIBA_BAR0_BASE", "\n"),
    between(shiba, "static const u32 shiba_known_caps[]", "\n"),
    between(shiba, "static bool shiba_cfg_known(", "\n}") + "\n}",
    between(shiba, "static int shiba_cfg_readback(", "static u32 shiba_cap_next("),
    between(shiba, "#define SHIBA_BAR0_WIN", "/*\n * Follow __pci_size_rom()"),
    between(shiba, "static const u32 shiba_bar_targets[]", "/* Resolve a possibly dropped bridge write"),
    between(shiba, "static bool shiba_bridge_matches(", "static void shiba_windows_report("),
    between(shiba, "static int shiba_atu_guard(", "static int shiba_atu_stage("),
    between(shiba, "static int shiba_bridge_mem_pair(", "static int shiba_bridge_mem("),
    between(shiba, "static int shiba_decode_close_bridge(", "/* Check the page and both commands"),
    between(shiba, "static int shiba_bar0_check(", "\n}") + "\n}",
    between(shiba, "static int shiba_bar0_read(", "/* BCM4398 uses"),
]


with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    (out / "pci-class.h").write_text("\n".join(class_parts))
    (out / "pci-probe.h").write_text("\n".join(parts))
    (out / "pci-msi.h").write_text("\n".join(msi_parts))
    (out / "pci-size.h").write_text("\n".join(size_parts))
    (out / "pci-scan.h").write_text("\n".join(scan_parts))
    (out / "pci-clock-wait.h").write_text("\n".join(clock_wait))
    (out / "pci-clock.h").write_text("\n".join(clock_parts))
    (out / "pci-l1ss.h").write_text("\n".join(l1ss_parts))
    (out / "pci-vc.h").write_text("\n".join(vc_parts))
    (out / "pci-claim.h").write_text("\n".join(claim_parts))
    (out / "pci-claim-core.h").write_text("\n".join(claim_core))
    host = (kernel / "drivers/soc/samsung/shiba-wlan-host.h").read_text()
    maps = [between(host, "struct shiba_host {", "\n};") + "\n};",
            between(host, "static const unsigned int shiba_window_index", "/* Check the original tree")]
    # Replay the driver's stop authorization, decoder shutdown, PMCSR
    # restore and final scan verification in one register model.
    root = (kernel / "drivers/soc/samsung/shiba-wlan-root-scan.h").read_text()
    (out / "host-config.h").write_text("\n".join((
        between(root, "struct shiba_root_image {", "/* Capture the idle bridge"),
        between(root, "static bool shiba_ep_word(", "\n}") + "\n}",
        between(root, "static bool shiba_config_verify(", "\n}") + "\n}",
    )))
    (out / "host-remove.h").write_text(
        between(host, "static int shiba_host_remove_bus(", "\n}") + "\n}")
    (out / "host-map.h").write_text("\n".join(maps))
    (out / "host-map-pci.h").write_text("\n".join((
        *assignment[:7],
        *(between(shiba, "#define SHIBA_" + name + "\t", "\n") for name in
          ("APP_XFER_PENDING", "RDLH_LINKUP", "PM_DSTATE", "EXP_CAP", "TRAIN_L0")),
        between(shiba, "static bool shiba_direct_config(", "static int shiba_ep_read_word("),
        between(shiba, "#define SHIBA_BAR0_WIN", "static int shiba_page_recheck("),
        *assignment[8:10],
        between(shiba, "static int shiba_atu_guard(", "static int shiba_decode_cycle("),
        *assignment[12:14],
        between(shiba, "static int shiba_bar0_read(", "/* Enable the endpoint first."),
    )))
    (out / "pci-match.h").write_text("\n".join(assignment))
    (out / "shiba-wlan-claim.h").write_text(
        (kernel / "drivers/soc/samsung/shiba-wlan-claim.h").read_text())
    stop = between((pci / "remove.c").read_text(), "static void pci_stop_dev(", "static void pci_destroy_dev(")
    assert stop.index("pci_pme_active(dev, false)") < stop.index("pci_dev_test_and_clear_added(dev)")
    (out / "root-pme.h").write_text(between(core, "static void __pci_pme_active(", "\n/**"))
    for name in ("shiba-wlan-root-scan.h", "shiba-wlan-live-config.h"):
        (out / name).write_text((kernel / "drivers/soc/samsung" / name).read_text())
    (out / "scan-capture.h").write_text(
        between(shiba, "#define SHIBA_CFG_BUSES", "\n") + "\n" +
        between(shiba, "static int shiba_ep_read_word(", "static bool shiba_live_route(") +
        between(shiba, "static bool shiba_decode_pending(", "\n}") + "\n}")
    live = [between(shiba, "#define SHIBA_" + name + "\t", "\n") for name in (
        "APP_LTSSM_ENABLE", "APP_XFER_PENDING", "RDLH_LINKUP", "PM_DSTATE",
        "EXP_CAP", "ATU_LAST_CTRL", "TRAIN_L0", "CFG_BASE", "CFG_BUSES",
        "CFG_TARGET", "CFG_LINK", "CFG_TYPE")]
    live += [between(shiba, "static const u32 shiba_cfg_live[]", "};") + "};",
             between(shiba, "static bool shiba_bridge_matches(", "\n}") + "\n}",
             between(shiba, "static bool shiba_direct_config(", "static int shiba_ep_read_word("),
             between(shiba, "static bool shiba_live_route(", "static int shiba_cfg_access(")]
    (out / "live-scan.h").write_text("\n".join(live))
    def run_model(model, *profile):
        exe = out / ("test-" + model)
        subprocess.run(["cc", *profile, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                        "-I", str(out), "-I", str(kernel / "include/uapi"),
                        Path(__file__).with_name(model + "-model.c"), "-o", exe], check=True)
        subprocess.run([exe], check=True)

    run_model("host-map")
    # Earlier kernels have the same restore policy but no repeat diagnostics.
    if "bool pme_child;" in (out / "shiba-wlan-live-config.h").read_text():
        run_model("host-map", "-DCONFIG_SHIBA_RAM_WLAN_STATION=1",
                  "-DCONFIG_SHIBA_RAM_WLAN_REPEAT=1")
    run_model("pci-probe", *probe_flags)
    for model in ("pci-msi", "pci-size", "pci-l1ss", "pci-vc", "root-scan", "live-scan", "claim"):
        run_model(model)
