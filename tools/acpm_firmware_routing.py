#!/usr/bin/env python3
"""Replay one pinned packaged ACPM router in modeled RAM; never access a device."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_SHA = '09fb2088639bc034dcd20df38f8f51fe57124900f9bd765ca8dcce708dcdc7ef'
BUNDLE_BYTES = 18663032
SNAPSHOT_SHA = 'e0d9bb75ee3e0583028a31267136d31a9ba9430dc50e177019c5e2ef14c4191f'
INVENTORY_CANONICAL_SHA = '47d5bd1df196a710becbffd7dcb544313b65cb7ec7eed8d287e27deadfcee634'
BASE = 0x31400
# A correlated file-layout origin, not a proven firmware image boundary/load contract.
TABLE = 0x9224
COUNT = 41
STRIDE = 72
ENTRY = 0x7124
HALT = 0x60000
OUTPUT = 0x62000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_image(path):
    if path.stat().st_size != BUNDLE_BYTES:
        raise ValueError('Expected the exact qualified bootloader bundle size')
    data = path.read_bytes()
    if sha(data) != BUNDLE_SHA:
        raise ValueError('Bootloader bundle digest mismatch')
    return data


def load_window(path):
    return load_image(path)[BASE:BASE + 0x10000]


def route(window, irq, status, *, owners=None):
    """Execute actual Thumb router and mailbox-address selector, without hooks replacing code."""
    emu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    emu.mem_map(0, 0x10000, UC_PROT_READ | UC_PROT_EXEC)
    emu.mem_write(0, window)
    if owners:
        for index, owner in owners.items():
            if not 0 <= index < COUNT or not 0 <= owner < 1 << 32:
                raise ValueError('Invalid modeled owner override')
            emu.mem_write(TABLE + index * STRIDE + 8, struct.pack('<I', owner))
    emu.mem_map(HALT, 0x3000, UC_PROT_READ | UC_PROT_WRITE)
    emu.mem_write(OUTPUT, b'\xff' * 4)
    for reg, value in [(UC_ARM_REG_SP, 0x61ff0), (UC_ARM_REG_LR, HALT | 1),
                       (UC_ARM_REG_R0, irq), (UC_ARM_REG_R1, status),
                       (UC_ARM_REG_R2, OUTPUT)]:
        emu.reg_write(reg, value)
    executed = []

    def code(machine, pc, size, _):
        if not (ENTRY <= pc < 0x7174 or 0x8588 <= pc < 0x85c0):
            raise ValueError(f'Unexpected execution outside isolated routines: {pc:#x}')
        executed.append(pc)

    emu.hook_add(UC_HOOK_CODE, code)
    emu.emu_start(ENTRY | 1, HALT, timeout=100000, count=10000)
    if emu.reg_read(UC_ARM_REG_PC) != HALT:
        raise ValueError('Router did not return within execution budget')
    channel = struct.unpack('<I', emu.mem_read(OUTPUT, 4))[0]
    return {'plugin_index': emu.reg_read(UC_ARM_REG_R0),
            'channel_index': None if channel == 0xffffffff else channel,
            'instructions': len(executed)}


def describe(path, *, inventory=None):
    window = load_window(path)
    snapshot_path = ROOT / 'tests/fixtures/shiba-acpm-descriptors.json'
    snapshot_bytes = snapshot_path.read_bytes()
    if sha(snapshot_bytes) != SNAPSHOT_SHA:
        raise ValueError('Saved descriptor fixture digest mismatch')
    snapshot = json.loads(snapshot_bytes)
    if inventory is None:
        inventory = json.loads((ROOT / 'tests/fixtures/shiba-acpm-inventory.json').read_text())
    if sha(json.dumps(inventory, sort_keys=True).encode()) != INVENTORY_CANONICAL_SHA:
        raise ValueError('Inventory fixture provenance/content mismatch')
    if inventory['table_offset'] != 0x8e00 or len(inventory['plugins']) != 8:
        raise ValueError('Unexpected observed plugin directory')
    plugins = []
    for index, observed in enumerate(inventory['plugins']):
        static = struct.unpack_from('<12I', window, 0x8e00 + index * 48)
        raw_name = window[static[11]:static[11] + 32]
        name = raw_name[:raw_name.index(0)].decode('ascii')
        expected = {'index': index, 'id': static[0], 'attached': static[8] & 0xff,
                    'stay': static[10] & 0xff, 'name_offset': static[11], 'name': name}
        if observed != expected:
            raise ValueError('Packaged plugin metadata differs from saved observation')
        plugins.append(expected)
    channels = []
    for index, captured in enumerate(snapshot['descriptor_words']):
        static = struct.unpack_from('<18I', window, TABLE + index * STRIDE)
        for column in [0, 1, 2, 3, 13, 14, 15, 16, 17]:
            if static[column] != captured[column]:
                raise ValueError('Packaged channel constants differ from saved observation')
        owner = static[2]
        if owner == 0 or owner & (owner - 1) or owner >= 1 << 8:
            raise ValueError('Owner is not a supported single plugin-slot bit')
        result = route(window, 1, 1 << index)
        if result['channel_index'] != index:
            raise ValueError('Router did not select the expected AP channel')
        slot = result['plugin_index']
        plugin = plugins[slot]
        channels.append({'channel_id': index, 'owner_mask': owner,
                         'plugin_index': slot, 'plugin_id': plugin['id'],
                         'plugin_name': plugin['name'],
                         'type_buffer': static[3] == 2,
                         'live_consumer_qualified': False})
    return {'scope': 'pinned packaged instructions in modeled RAM plus saved channel constants',
            'bootloader_sha256': BUNDLE_SHA, 'file_layout_base': BASE,
            'packaged_framework_header_words': list(struct.unpack_from('<4I', window, 0xa000)),
            'framework_initialization_executed': False,
            'installed_binary_match_proven': False, 'activation_ready': False,
            'irq_delivery_proven': False,
            'limits': ['Only the isolated packaged router and address selector execute.',
                       'Its caller filters AP queue channels before routing; routing is not IRQ delivery.',
                       'Matched emitted metadata does not prove the entire installed firmware binary.',
                       'No payload, firmware lifetime, coherence, AP consumer or MMIO authority is qualified.'],
            'snapshot_sha256': sha(snapshot_path.read_bytes()),
            'inventory_canonical_sha256': sha(json.dumps(inventory, sort_keys=True).encode()),
            'inventory_capture_sha256': inventory['capture_sha256'],
            'execution': {'single_channel_cases': len(channels)},
            'code_sha256': {'router_7124_7178': sha(window[0x7124:0x7178]),
                            'mailbox_selector_8588_85d8': sha(window[0x8588:0x85d8]),
                            'caller_plugin_index_79e4_79f2': sha(window[0x79e4:0x79f2])},
            'channels': channels}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bootloader', type=Path)
    args = parser.parse_args()
    try:
        result = describe(args.bootloader)
    except (OSError, ValueError, IndexError, UnicodeError, UcError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
