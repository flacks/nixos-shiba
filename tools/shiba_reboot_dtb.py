"""Add only a fixed reboot selector child to the pinned public stock DT bundle.

This changes host bytes for a new RAM image. It performs no register access,
firmware invocation, kernel build or device operation. ABL overlay application
and the resulting live binding remain separate runtime acceptance checks.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct


BUNDLE_SHA256 = 'fccdfd5849451338dc2574f321fc690b32e979792a976a8b174c807d04632ff3'
PMU = '/system-controller@15460000'
CHILD = PMU + '/reboot-mode'


def require(value, message):
    if not value:
        raise ValueError(message)


def inspect(blob):
    """Strict parser for the exact v17 packed stock layout; retain raw bytes."""
    require(isinstance(blob, bytes) and len(blob) >= 56, 'Short DTB')
    header = list(struct.unpack_from('>10I', blob))
    magic, total, start, strings, reserve, version, last, cpu, names_size, size = header
    require(magic == 0xd00dfeed and total == len(blob) and version == 17 and last == 16,
            'Unexpected DTB header')
    require(reserve == 40 and start == 56 and blob[40:56] == bytes(16) and
            strings == start + size and total == strings + names_size and size % 4 == 0,
            'Unexpected DTB regions or reservation table')
    names = blob[strings:]
    require(names and names[-1:] == b'\0', 'Unterminated property-name table')
    cursor, stack, nodes, ends = start, [], {}, {}
    while cursor < strings:
        position = cursor
        token = struct.unpack_from('>I', blob, cursor)[0]
        cursor += 4
        if token == 1:
            end = blob.find(b'\0', cursor, strings)
            require(end >= 0, 'Unterminated node')
            name = blob[cursor:end].decode('ascii')
            require('/' not in name and (bool(stack) == bool(name)), 'Invalid node name')
            cursor = (end + 4) & ~3
            require(cursor <= strings and not any(blob[end:cursor]), 'Invalid node padding')
            path = (stack[-1] if stack else '') + '/' + name
            if path != '/':
                path = path.replace('//', '/')
            require(path not in nodes, 'Repeated node')
            nodes[path] = {}
            stack.append(path)
        elif token == 2:
            require(bool(stack), 'Unmatched node end')
            ends[stack.pop()] = position
        elif token == 3:
            require(bool(stack) and cursor + 8 <= strings, 'Property outside node')
            length, name_offset = struct.unpack_from('>II', blob, cursor)
            cursor += 8
            require(name_offset < len(names), 'Property name outside table')
            end = names.find(b'\0', name_offset)
            require(end > name_offset, 'Invalid property name')
            name = names[name_offset:end].decode('ascii')
            require(name not in nodes[stack[-1]], 'Repeated property')
            stop = cursor + length
            padded = (stop + 3) & ~3
            require(padded <= strings and not any(blob[stop:padded]), 'Invalid property extent')
            nodes[stack[-1]][name] = blob[cursor:stop]
            cursor = padded
        elif token == 4:
            continue
        elif token == 9:
            require(not stack and '/' in nodes and cursor == strings, 'Invalid FDT end')
            return {'header': header, 'nodes': nodes, 'ends': ends}
        else:
            raise ValueError('Unexpected FDT token')
    raise ValueError('Missing FDT end')


def add_bootloader_mode(blob):
    before = inspect(blob)
    nodes = before['nodes']
    require(nodes['/'].get('compatible') == b'google,zuma\0', 'Unexpected SoC tree')
    require(PMU in nodes and nodes[PMU].get('compatible') == b'samsung,gs101-pmu\0syscon\0' and
            nodes[PMU].get('reg') == struct.pack('>3I', 0, 0x15460000, 0x10000),
            'Unexpected stock PMU binding')
    require(CHILD not in nodes and not any(path.startswith(CHILD + '/') for path in nodes),
            'Reboot child already exists')
    header = before['header'].copy()
    names = blob[header[3]:]
    properties = {'compatible': b'syscon-reboot-mode\0', 'offset': struct.pack('>I', 0x810),
                  'mask': bytes.fromhex('ffffffff'), 'mode-bootloader': struct.pack('>I', 0xfc)}
    node_name = b'reboot-mode\0'
    insertion = struct.pack('>I', 1) + node_name + bytes(-len(node_name) % 4)
    for name, value in properties.items():
        encoded = name.encode() + b'\0'
        offset = names.find(encoded)
        if offset == -1:
            offset = len(names)
            names += encoded
        insertion += struct.pack('>3I', 3, len(value), offset) + value + bytes(-len(value) % 4)
    insertion += struct.pack('>I', 2)
    position = before['ends'][PMU]
    body = blob[40:position] + insertion + blob[position:header[3]] + names
    header[1] = 40 + len(body)
    header[3] += len(insertion)
    header[8] = len(names)
    header[9] += len(insertion)
    output = struct.pack('>10I', *header) + body
    after = inspect(output)['nodes']
    require(after.get(CHILD) == properties and
            {path: props for path, props in after.items() if path != CHILD} == nodes,
            'Unexpected DT semantic delta')
    return output


def split_bundle(blob):
    offset, result = 0, []
    while offset < len(blob):
        require(offset + 40 <= len(blob), 'Short bundled DTB header')
        magic, size = struct.unpack_from('>II', blob, offset)
        require(magic == 0xd00dfeed and 56 <= size <= len(blob) - offset, 'Invalid bundled extent')
        result.append(blob[offset:offset + size])
        offset += size
        require(len(result) <= 4, 'Unexpected DTB count')
    return result


def patch_bundle(blob):
    require(hashlib.sha256(blob).hexdigest() == BUNDLE_SHA256, 'Unpinned public bundle')
    parts = split_bundle(blob)
    require(len(parts) == 4, 'Unexpected stock DTB count')
    return b''.join(add_bootloader_mode(part) for part in parts)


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
                      'dtbs': 4, 'added_child': CHILD, 'hardware_tested': False}))


if __name__ == '__main__':
    main()
