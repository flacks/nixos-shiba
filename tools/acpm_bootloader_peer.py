#!/usr/bin/env python3
"""Replay exact bootloader handshake fragments against synthetic register schedules."""
import argparse
import json
from pathlib import Path
import struct

from unicorn import (Uc, UcError, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE,
                     UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_W8
import acpm_firmware_routing as routing

BL31 = (2470912, 114688)
BL2 = (78848, 536576)


def run_fragment(blob, entry, end, schedules, writable, initial=()):
    for sequence in schedules.values():
        if not sequence or any(type(v) is not int or not 0 <= v < 1 << 32 for v in sequence):
            raise ValueError('Expected nonempty u32 synthetic register schedules')
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cpu.mem_map(0, (len(blob) + 4095) & ~4095, UC_PROT_READ | UC_PROT_EXEC)
    cpu.mem_write(0, blob)
    for page in (0x100d0000, 0x15040000, 0x15110000):
        cpu.mem_map(page, 4096, UC_PROT_READ | UC_PROT_WRITE)
    for address, value in initial:
        if type(value) is not int or not 0 <= value < 1 << 32:
            raise ValueError('Expected u32 initial register value')
        cpu.mem_write(address, struct.pack('<I', value))
    reads, writes, visits = [], [], []
    positions = {address: 0 for address in schedules}

    def code(machine, pc, size, _):
        if not (entry <= pc and pc + size <= end):
            raise ValueError(f'Unexpected code outside selected fragment: {pc:#x}')
        visits.append(pc)

    def memory(machine, access, address, size, value, _):
        if size != 4:
            raise ValueError('Unexpected non-u32 register access')
        if access == UC_MEM_WRITE:
            if address not in writable:
                raise ValueError(f'Unexpected register write: {address:#x}')
            writes.append([address, value])
        else:
            if address in schedules:
                sequence = schedules[address]
                pos = positions[address]
                value = sequence[min(pos, len(sequence) - 1)]
                positions[address] = pos + 1
                machine.mem_write(address, struct.pack('<I', value))
            elif address in {a for a, v in initial}:
                value = struct.unpack('<I', machine.mem_read(address, 4))[0]
            else:
                raise ValueError(f'Unexpected register read: {address:#x}')
            reads.append([address, value])

    cpu.hook_add(UC_HOOK_CODE, code)
    cpu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, memory)
    cpu.emu_start(entry, end, timeout=100000, count=256)
    pc = cpu.reg_read(UC_ARM64_REG_PC)
    return {'reached_end': pc == end, 'stop_pc': pc, 'writes': writes, 'reads': reads,
            'instruction_visits': len(visits), 'w8': cpu.reg_read(UC_ARM64_REG_W8),
            'bounded_host_replay': True, 'firmware_timeout_inferred': False}


def handshake(blob, status, magic, pmu=0x80000000):
    return run_fragment(blob, 0xacc8, 0xad28,
                        {0x1511002c: status, 0x1511008c: magic},
                        {0x15040040, 0x100d0100, 0x15110024, 0x1511008c, 0x15110040},
                        [(0x100d0100, pmu)])


def ready(blob, magic):
    return run_fragment(blob, 0x17fbc, 0x17fe8, {0x1511008c: magic}, set())


def describe(path):
    routing.describe(path)  # Retain exact bundle and captured fixture identity gates.
    image = routing.load_image(path)
    blob = image[BL31[0]:BL31[0] + BL31[1]]
    return {'scope': 'pinned packaged BL31 handshake and BL2 ready fragments with scripted synthetic register reads',
            'bundle_sha256': routing.BUNDLE_SHA,
            'bl31_file_offset': BL31[0], 'bl31_bytes': BL31[1],
            'fragment_sha256': {'bl31': routing.sha(blob[0xacc8:0xad28]),
                                'bl2': routing.sha(image[BL2[0]+0x17fbc:BL2[0]+0x17fe8])},
            'hardware_executed': False, 'activation_ready': False,
            'installed_binary_match_proven': False, 'full_power_transition_executed': False,
            'limits': ['Every register is synthetic emulator storage, never host/device MMIO.',
                       'Read schedules inject response status and magic; no real firmware or control calls run.',
                       'Host budgets are not BL31 firmware timeouts; BL2 has a ten-million-iteration countdown, not a proven wall time.',
                       'BL31 stops before subsequent clock/power writes; BL2 stops before following helper calls; complete transitions are omitted.',
                       'Packaged peer access does not establish live concurrency, Linux receive policy or ownership.'],
            'bl2_ready_cases': {
                'observed': ready(image[BL2[0]:BL2[0]+BL2[1]], [0,0x1234abcd]),
                'not_observed': ready(image[BL2[0]:BL2[0]+BL2[1]], [0])},
            'cases': {
                'completed': handshake(blob, [0,8], [0xabcd1234,0]),
                'status_with_other_bit': handshake(blob, [0x28], [0]),
                'magic_not_cleared': handshake(blob, [8], [0xabcd1234]),
                'other_bit_then_exact': handshake(blob, [0x28,8], [0])}}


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
