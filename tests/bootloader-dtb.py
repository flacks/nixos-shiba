"""Exercise the actual FDT insertion with synthetic and signed public trees."""
import argparse
import importlib.util
from pathlib import Path
import struct


root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('dtb', root / 'tools/shiba_reboot_dtb.py')
assert spec and spec.loader
assert Path(spec.origin).is_file(), 'Missing bounded reboot DT transformation'
dtb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dtb)


def fixture(compatible=b'samsung,gs101-pmu\0syscon\0', existing=False):
    strings = b'compatible\0reg\0'
    def node(name):
        data = name.encode() + b'\0'
        return struct.pack('>I', 1) + data + bytes(-len(data) % 4)
    def prop(name, value):
        return struct.pack('>3I', 3, len(value), strings.index(name.encode() + b'\0')) + value + bytes(-len(value) % 4)
    end = struct.pack('>I', 2)
    tree = (node('') + prop('compatible', b'google,zuma\0') + node('system-controller@15460000') +
            prop('compatible', compatible) + prop('reg', struct.pack('>3I', 0, 0x15460000, 0x10000)))
    if existing:
        tree += node('reboot-mode') + end
    tree += end + node('unrelated') + prop('compatible', b'example,untouched\0') + end + end + struct.pack('>I', 9)
    offset = 56 + len(tree)
    return struct.pack('>10I', 0xd00dfeed, offset + len(strings), 56, offset, 40, 17, 16, 0,
                       len(strings), len(tree)) + bytes(16) + tree + strings


def refused(data):
    try:
        dtb.add_bootloader_mode(data)
    except ValueError:
        return
    raise AssertionError('Unsafe tree admitted')


original = fixture()
patched = dtb.add_bootloader_mode(original)
before = dtb.inspect(original)
after = dtb.inspect(patched)
child = '/system-controller@15460000/reboot-mode'
assert set(after['nodes']) == set(before['nodes']) | {child}
assert after['nodes'][child] == {'compatible': b'syscon-reboot-mode\0',
                                'offset': struct.pack('>I', 0x810),
                                'mask': bytes.fromhex('ffffffff'),
                                'mode-bootloader': struct.pack('>I', 0xfc)}
assert {k: v for k, v in after['nodes'].items() if k != child} == before['nodes']
assert patched[40:56] == original[40:56]
refused(patched)
refused(fixture(existing=True))
refused(fixture(compatible=b'google,zuma-pmu\0'))
refused(original[:-1])
refused(original + b'\0')
corrupt = bytearray(original)
struct.pack_into('>I', corrupt, 12, 48)
refused(bytes(corrupt))
corrupt = bytearray(original)
struct.pack_into('>I', corrupt, 56, 8)
refused(bytes(corrupt))
try:
    dtb.patch_bundle(original)
except ValueError:
    pass
else:
    raise AssertionError('Unpinned bundle admitted')

parser = argparse.ArgumentParser()
parser.add_argument('--bundle', type=Path)
args = parser.parse_args()
if args.bundle:
    raw = args.bundle.read_bytes()
    output = dtb.patch_bundle(raw)
    blobs = dtb.split_bundle(output)
    assert len(blobs) == 4
    for old, new in zip(dtb.split_bundle(raw), blobs):
        a, b = dtb.inspect(old)['nodes'], dtb.inspect(new)['nodes']
        assert set(b) == set(a) | {child}
        assert {k: v for k, v in b.items() if k != child} == a
    print('PASS four signed public DTBs: only the fixed reboot-mode child added')
print('PASS reboot DT insertion, preservation and malformed/provenance refusals')
