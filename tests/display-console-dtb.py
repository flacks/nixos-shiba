"""Verify the generated Shiba display overlay against the signed base DTB."""

from pathlib import Path
import struct
import sys


FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_NOP = 4
FDT_END = 9


def fdt(blob):
    if blob[:4] != b"\xd0\x0d\xfe\xed":
        raise ValueError("not an FDT")
    return struct.unpack_from(">I", blob, 4)[0]


def base_at(blob, index):
    cursor = 0
    for _ in range(index + 1):
        size = fdt(blob[cursor:])
        cursor += size
    return blob[cursor - size:cursor]


def parse(blob):
    magic, total, off_struct, off_strings = struct.unpack_from(">4I", blob, 0)
    if magic != 0xd00dfeed or total != len(blob):
        raise ValueError("not a complete FDT")
    strings = blob[off_strings:]
    nodes = {}
    stack = []
    cursor = off_struct
    while True:
        tag = struct.unpack_from(">I", blob, cursor)[0]
        cursor += 4
        if tag == FDT_BEGIN_NODE:
            end = blob.index(b"\0", cursor)
            name = blob[cursor:end].decode()
            cursor = (end + 4) & ~3
            stack.append(name)
            nodes["/".join(stack) or "/"] = {}
        elif tag == FDT_END_NODE:
            stack.pop()
        elif tag == FDT_PROP:
            size, nameoff = struct.unpack_from(">II", blob, cursor)
            cursor += 8
            name = strings[nameoff:strings.index(b"\0", nameoff)].decode()
            nodes["/".join(stack) or "/"][name] = blob[cursor:cursor + size]
            cursor = (cursor + size + 3) & ~3
        elif tag == FDT_NOP:
            continue
        elif tag == FDT_END:
            break
        else:
            raise ValueError(f"unknown FDT token {tag}")
    return nodes


def main():
    base = parse(base_at(Path(sys.argv[1]).read_bytes(), 3))
    overlay = parse(Path(sys.argv[2]).read_bytes())
    fragments = [
        name for name in overlay
        if name.count("/") == 1 and name.startswith("/fragment@")
    ]
    assert len(fragments) == 2, fragments
    targets = []
    for fragment in fragments:
        node = overlay[fragment]
        target = node["target-path"].rstrip(b"\0").decode()
        targets.append(target)
        if target == "/":
            parent = fragment + "/__overlay__/reserved-memory"
            splash = [
                name for name in overlay
                if name.startswith(parent + "/splash@") and name.count("/") == parent.count("/") + 1
            ]
            assert len(splash) == 1, splash
            region = overlay[splash[0]]
            assert splash[0].endswith("/splash@fac00000")
            # address-cells=2, size-cells=1: two 32-bit address cells and one
            # 32-bit size cell, exactly as ABL consumes the base tree.
            assert region["reg"] == struct.pack(">III", 0, 0xfac00000, 1080 * 2400 * 4)
            assert region["no-map"] == b""
        else:
            assert target == "/chosen"
            framebuffer = overlay[
                fragment + "/__overlay__/framebuffer"
            ]
            assert framebuffer["compatible"] == b"simple-framebuffer\0"
            assert framebuffer["width"] == struct.pack(">I", 1080)
            assert framebuffer["height"] == struct.pack(">I", 2400)
            assert framebuffer["stride"] == struct.pack(">I", 1080 * 4)
            assert framebuffer["format"] == b"a8r8g8b8\0"
            assert framebuffer["memory-region"] == struct.pack(">I", 1)
    assert sorted(targets) == ["/", "/chosen"]
    assert "/drmdecon@19470000" in base
    assert "/drmdpp@19900000" in base
    assert base["/"]["#address-cells"] == struct.pack(">I", 2)
    assert base["/"]["#size-cells"] == struct.pack(">I", 1)
    if len(sys.argv) > 4 and sys.argv[3] == "--merged":
        merged = parse(Path(sys.argv[4]).read_bytes())
        splash = [name for name in merged
                  if name.rsplit("/", 1)[0] == "/reserved-memory"
                  and name.split("/")[-1].startswith("splash@")
                  and merged[name]["reg"] == struct.pack(">III", 0, 0xfac00000, 1080 * 2400 * 4)]
        assert len(splash) == 1, splash
        assert merged[splash[0]]["no-map"] == b""
        framebuffer = merged["/chosen/framebuffer"]
        source = overlay[fragment + "/__overlay__/framebuffer"]
        for name in ("width", "height", "stride", "format", "compatible"):
            assert framebuffer[name] == source[name], name
        assert framebuffer["memory-region"] == merged[splash[0]]["phandle"]
    print("PASS overlay reserves splash@fac00000 and adds chosen/framebuffer")


if __name__ == "__main__":
    main()
