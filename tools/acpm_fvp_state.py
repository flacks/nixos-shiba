#!/usr/bin/env python3
"""Replay the pinned FVP reducer with explicit state and omitted logging calls."""
import argparse
import json
from pathlib import Path
import struct

from unicorn import (Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE,
                     UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE,
                     UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R3, UC_ARM_REG_R7, UC_ARM_REG_R9, UC_ARM_REG_PC,
                               UC_ARM_REG_LR, UC_ARM_REG_SP)
import acpm_firmware_routing as routing

STATE = 0x2db8c
CAP_FLAG = 0x2bba8
PLUGIN = 0x8e60
OPS = 0x9dd0
HALT = 0x60000
LOG_CALLS = (0x1e2e6, 0x1e2f6, 0x1e308)


def reduce_state(window, index, words, cap_enabled):
    if type(index) is not int or not 0 <= index < 20:
        raise ValueError('Expected record index0..19')
    if (len(words) != 9 or any(type(v) is not int or not 0 <= v < 1 << 32 for v in words)
            or type(cap_enabled) is not int or not 0 <= cap_enabled < 1 << 32):
        raise ValueError('Expected nine u32 words and a u32 cap flag')
    record = STATE + 36 * index
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0, 0x58000, UC_PROT_READ | UC_PROT_EXEC)
    cpu.mem_write(0, window)
    cpu.mem_protect(0x2d000, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(HALT, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
    for address, value in [(0x2db88, PLUGIN), (PLUGIN + 8, OPS), (CAP_FLAG, cap_enabled)]:
        cpu.mem_write(address, struct.pack('<I', value))
    cpu.mem_write(record, struct.pack('<9I', *words))
    for reg, value in [(UC_ARM_REG_R0, index), (UC_ARM_REG_SP, 0x61f00),
                       (UC_ARM_REG_LR, HALT | 1)]:
        cpu.reg_write(reg, value)
    writes, omitted, executed = [], [], []
    log_target = struct.unpack_from('<I', window, OPS + 0x38)[0]

    def code(machine, pc, size, _):
        if not 0x1e294 <= pc < 0x1e350:
            raise ValueError(f'Unexpected code outside reducer: {pc:#x}')
        executed.append(pc)
        if pc in LOG_CALLS:
            if bytes(machine.mem_read(pc, size)) != b'\x98\x47':
                raise ValueError('Expected pinned BLX r3 logging call')
            if machine.reg_read(UC_ARM_REG_R3) != log_target:
                raise ValueError('Unexpected omitted callback target')
            omitted.append(pc)
            machine.reg_write(UC_ARM_REG_PC, (pc + 2) | 1)

    def memory(machine, access, address, size, value, _):
        if 0x60000 <= address and address + size <= 0x62000:
            return
        if access == UC_MEM_WRITE:
            if address != record or size != 4:
                raise ValueError(f'Unexpected reducer write: {address:#x}')
            writes.append(value)
            return
        spans = [(0x1e350, 0x1e368), (record, record + 36),
                 (0x2db88, 0x2db8c), (PLUGIN + 8, PLUGIN + 12),
                 (OPS + 0x38, OPS + 0x3c), (CAP_FLAG, CAP_FLAG + 4)]
        if not any(a <= address and address + size <= b for a, b in spans):
            raise ValueError(f'Unexpected reducer read: {address:#x}')

    cpu.hook_add(UC_HOOK_CODE, code)
    cpu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, memory)
    cpu.emu_start(0x1e295, HALT, timeout=100000, count=10000)
    if cpu.reg_read(UC_ARM_REG_PC) != HALT:
        raise ValueError('Reducer did not return within budget')
    after = list(struct.unpack('<9I', cpu.mem_read(record, 36)))
    return {'index': index, 'before': list(words), 'after': after,
            'cap_enabled': cap_enabled, 'return_value': cpu.reg_read(UC_ARM_REG_R0),
            'word0_writes': writes, 'input_slots_unchanged': after[1:] == list(words)[1:],
            'extra5_second_word': after[2] if index == 0 else None,
            'omitted_logging_call_pcs': omitted, 'instruction_hook_visits': len(executed)}


def store_peer(window, index, bank, value):
    if type(index) is not int or not 0 <= index < 20 or type(bank) is not int or bank not in (1,2,3,4,26):
        raise ValueError('Expected record0..19 and supported non-AP bank1,2,3,4,26')
    if type(value) is not int or not 0 <= value < 1 << 32:
        raise ValueError('Expected a u32 input value')
    record = STATE + 36 * index
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0, 0x58000, UC_PROT_READ | UC_PROT_EXEC)
    cpu.mem_write(0, window)
    cpu.mem_protect(0x2d000, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(HALT, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
    before = list(range(0x10, 0x19))
    cpu.mem_write(record, struct.pack('<9I', *before))
    cpu.mem_write(0x61f10, struct.pack('<I', index))
    for reg, seed in [(UC_ARM_REG_SP, 0x61f00), (UC_ARM_REG_R0, index),
                      (UC_ARM_REG_R7, bank), (UC_ARM_REG_R9, value)]:
        cpu.reg_write(reg, seed)
    writes = []

    def code(machine, pc, size, _):
        if not (0x1e656 <= pc and pc + size <= 0x1e672 or
                0x1e6d4 <= pc and pc + size <= 0x1e6e6):
            raise ValueError(f'Unexpected code outside peer-store fragments: {pc:#x}')

    def memory(machine, access, address, size, written, _):
        if access == UC_MEM_WRITE:
            if not (record <= address and address + size <= record + 36):
                raise ValueError(f'Unexpected peer-store destination: {address:#x}')
            writes.append({'address': address, 'size': size, 'value': written})
        elif not any(a <= address and address + size <= b for a, b in
                     [(0x61f10,0x61f14), (0x1e6c4,0x1e6c8), (0x1e87c,0x1e880)]):
            raise ValueError(f'Unexpected peer-store read: {address:#x}')

    cpu.hook_add(UC_HOOK_CODE, code)
    cpu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, memory)
    stop = 0x1e6e6 if bank == 4 else 0x1e672
    cpu.emu_start((0x1e656 if bank == 26 else 0x1e6d4) | 1, stop,
                  timeout=100000, count=1000)
    if cpu.reg_read(UC_ARM_REG_PC) != stop:
        raise ValueError('Peer-store fragment did not reach bounded stop')
    after = list(struct.unpack('<9I', cpu.mem_read(record, 36)))
    return {'index': index, 'bank': bank, 'before': before, 'after': after,
            'writes': writes, 'stopped_before_calls': True,
            'extra5_second_word': after[2] if index == 0 else None}


def describe(path):
    routing.describe(path)  # Retain bundle/captured descriptor/inventory identity gates.
    image = routing.load_image(path)
    window = image[routing.BASE:routing.BASE + 0x58000]
    return {'scope': 'packaged reducer with explicit synthetic state and omitted logging',
            'bundle_sha256': routing.BUNDLE_SHA,
            'activation_ready': False, 'hardware_executed': False,
            'full_handler_executed': False, 'installed_binary_match_proven': False,
            'limits': ['Only reducer0x1e294 and bounded peer-store fragments execute; three reducer logging call sites are skipped.',
                       'Skipped callbacks preserve modeled registers; initialization is not executed.',
                       'State9-word records and plugin/global pointers are synthetic inputs.',
                       'Extra5 second word is record0 word2, not reduced word0.',
                       'No AP consumer, frequency units, peer identity, hardware effect or lifetime qualified.'],
            'peer_stores': [store_peer(window, 0, bank, 0x12345678) for bank in (1,2,3,4,26)],
            'cases': {
                'maximum': reduce_state(window, 0, [0,100,200,900,400,500,600,700,0xfeedface], 0),
                'cap_without_net_change': reduce_state(window, 0, [700,100,200,900,400,500,600,700,0xfeedface], 1),
                'unchanged': reduce_state(window, 19, [900,100,200,900,400,500,600,700,0xfeedface], 0),
                'unsigned': reduce_state(window, 1, [0,0,0xffffffff,0x80000000,0,0,0,0,0xfeedface], 0)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bootloader', type=Path)
    args = parser.parse_args()
    try:
        result = describe(args.bootloader)
    except (OSError, ValueError, IndexError, UcError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
