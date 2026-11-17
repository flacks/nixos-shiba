"""Construct the fixed selector-test DT bundle using the qualified stock parser.

Only host bytes change. No register access, restart, kernel build or device
operation occurs; bootloader overlays and live binding remain separate tests.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import types


QUALIFIED_SHA256 = 'fa7b1f40c9b2b1d33ee62822a34fa313306ea8d699ba3ec94f07cd41002284f3'
COMPATIBLE = b'google,shiba-bootloader-selector-test\0'
GENERIC = b'syscon-reboot-mode\0'


def require(value, message):
    if not value:
        raise ValueError(message)


def _qualified():
    path = Path(__file__).with_name('shiba_reboot_dtb.py')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == QUALIFIED_SHA256,
            'Qualified reboot constructor source changed')
    module = types.ModuleType('qualified_shiba_reboot_dtb')
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def _selector_mode(blob):
    qualified = _qualified()
    before = qualified.inspect(blob)
    header = before['header'].copy()
    nodes = before['nodes']
    expected = {'compatible': GENERIC, 'offset': struct.pack('>I', 0x810),
                'mask': struct.pack('>I', 0xffffffff),
                'mode-bootloader': struct.pack('>I', 0xfc)}
    require(nodes['/'].get('compatible') == b'google,zuma\0' and
            nodes.get(qualified.PMU, {}).get('compatible') == b'samsung,gs101-pmu\0syscon\0' and
            nodes[qualified.PMU].get('reg') == struct.pack('>3I', 0, 0x15460000, 0x10000),
            'Unexpected qualified stock root or PMU')
    require(nodes.get(qualified.CHILD) == expected and
            not any(path.startswith(qualified.CHILD + '/') for path in nodes),
            'Expected the exact qualified generic reboot child')
    names = blob[header[3]:]
    name_offset = names.find(b'compatible\0')
    require(name_offset >= 0, 'Missing compatible property name')
    old = (struct.pack('>3I', 3, len(GENERIC), name_offset) +
           GENERIC + bytes(-len(GENERIC) % 4))
    new = (struct.pack('>3I', 3, len(COMPATIBLE), name_offset) +
           COMPATIBLE + bytes(-len(COMPATIBLE) % 4))
    position = blob.find(old, header[2], header[3])
    require(position >= 0 and blob.find(old, position + 1, header[3]) == -1,
            'Ambiguous generic compatible encoding')
    delta = len(new) - len(old)
    body = blob[40:position] + new + blob[position + len(old):]
    header[1] += delta
    header[3] += delta
    header[9] += delta
    output = struct.pack('>10I', *header) + body
    after = qualified.inspect(output)['nodes']
    selected = dict(expected, compatible=COMPATIBLE)
    require(after.get(qualified.CHILD) == selected and
            {k: v for k, v in after.items() if k != qualified.CHILD} ==
            {k: v for k, v in nodes.items() if k != qualified.CHILD},
            'Unexpected selector DT semantic delta')
    return output


def patch_bundle(blob):
    qualified = _qualified()
    generic = qualified.patch_bundle(blob)
    return b''.join(_selector_mode(part) for part in qualified.split_bundle(generic))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        output = patch_bundle(args.bundle.read_bytes())
        with args.output.open('xb') as stream:
            stream.write(output)
    except (OSError, ValueError, UnicodeError, struct.error) as error:
        parser.error(str(error))
    print(json.dumps({'bytes': len(output), 'sha256': hashlib.sha256(output).hexdigest(),
                      'dtbs': 4, 'selector_child': '/system-controller@15460000/reboot-mode',
                      'compatible': COMPATIBLE[:-1].decode(), 'hardware_tested': False}))


if __name__ == '__main__':
    main()
