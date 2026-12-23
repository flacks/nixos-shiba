# SPDX-License-Identifier: GPL-2.0-only
"""Generate a private lib/devres.c overlay from the matching Android common tree."""
from hashlib import sha256
import sys

source = sys.stdin.buffer.read()
if sha256(source).hexdigest() != "993bf4598887c4dd6b0220fec9dfd58a112551baa6098347fc1e33c0eb8a23d6":
    raise SystemExit("Expected lib/devres.c from Android common 514632557abd")
code = source.decode()
if sys.argv[1:] == ["--power"]:
    # The pin controller uses devm_ioremap directly, unlike the PCIe driver.
    anchor = "\t\taddr = ioremap_np(offset, size);\n\t\tbreak;\n\t}\n\n" \
             "\tif (addr) {\n\t\t*ptr = addr;\n\t\tdevres_add(dev, ptr);"
    if code.count(anchor) != 1:
        raise SystemExit("Unexpected managed mapping context")
    code = code.replace(anchor, anchor + """
		if (offset == 0x13040000 && size == 0x1000) {
			struct resource pins = DEFINE_RES_MEM(offset, size);

			shiba_map(dev, &pins, addr);
		}""")
elif sys.argv[1:]:
    raise SystemExit("usage: overlay.py [--power]")
for anchor, change in [
    ("enum devm_ioremap_type {", '#include "clock-observer.h"\n\nenum devm_ioremap_type {'),
    ("\tiounmap(*(void __iomem **)res);",
     "\tshiba_unmap(*(void __iomem **)res);\n\tiounmap(*(void __iomem **)res);"),
    ("\tiounmap(addr);\n}\nEXPORT_SYMBOL(devm_iounmap);",
     "\tshiba_unmap(addr);\n\tiounmap(addr);\n}\nEXPORT_SYMBOL(devm_iounmap);"),
    ("\treturn dest_ptr;", "\tshiba_map(dev, res, dest_ptr);\n\treturn dest_ptr;"),
]:
    if code.count(anchor) != 1:
        raise SystemExit("Unexpected devres context")
    code = code.replace(anchor, change)
sys.stdout.write(code)
