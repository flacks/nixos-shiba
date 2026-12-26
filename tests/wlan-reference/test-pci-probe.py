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
header = (kernel / "include/linux/pci.h").read_text()
ioport = (kernel / "include/linux/ioport.h").read_text()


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

# Compile the original function bodies. The C fixture supplies device
# state, config accesses and identity resource translation on the host.
flags = ("IO", "MEM", "BUS", "PREFETCH", "READONLY", "SIZEALIGN",
         "MEM_64", "DISABLED", "UNSET", "ROM_ENABLE")
parts = [re.search(r"^#define IORESOURCE_" + flag + r"\s+.*$", ioport, re.M)[0]
         for flag in flags]
parts += [
    between(probe, "static u64 pci_size(", "void pci_read_bridge_bases("),
    between(access, "static inline int pcie_cap_version(", "int pcie_capability_clear_and_set_dword("),
    between(header, "static inline int pcie_capability_clear_and_set_word(",
            "static inline int pcie_capability_set_dword("),
    between(header, "static inline int pcie_capability_clear_word(",
            "static inline int pcie_capability_clear_dword("),
    between(header, "static inline struct pci_dev *pcie_find_root_port(",
            "static inline bool pci_dev_is_disconnected("),
    between(core, "int pcie_get_mps(struct pci_dev *dev)", "static enum pci_bus_speed to_pcie_link_speed("),
    between(aspm, "void pci_bridge_reconfigure_ltr(", "/* Recheck latencies"),
    between(probe, "static void pci_configure_mps(", "static void pci_dev3_init("),
    between(probe, "bool pcie_relaxed_ordering_enabled(", "static void pci_release_capabilities("),
]

with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    (out / "pci-probe.h").write_text("\n".join(parts))
    exe = out / "test-pci-probe"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-I", str(out), "-I", str(kernel / "include/uapi"),
                    Path(__file__).with_name("pci-probe-model.c"), "-o", exe], check=True)
    subprocess.run([exe], check=True)
