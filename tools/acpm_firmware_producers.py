#!/usr/bin/env python3
"""Replay pinned producer fragments with explicit RAM/register models; no device I/O."""
import argparse
import json
from pathlib import Path
import struct

from unicorn import (Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE,
                     UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE,
                     UC_PROT_ALL, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                               UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC)
import acpm_firmware_routing as routing

BUS = 0xa5100000                 # Synthetic register page, never a host/device mapping.
PAYLOAD = 0x50000
STACK = 0x61f00
HALT = 0x60000
GET = [(0x78fc, 0x7918), (0x794a, 0x7954)]
PUBLISH = [(0x7720, 0x774a)]
BANKS = (0, 1, 2, 3, 4, 26)      # Actual 0x8588 selector's supported bit positions.


class Model:
    def __init__(self, window, channel):
        if channel not in (3, 5, 6):
            raise ValueError('Only the three explicit producer cases are modeled')
        self.channel = channel
        self.descriptor = routing.TABLE + channel * routing.STRIDE
        self.slot = 4 if channel == 3 else 2
        self.plugin = 0x8e00 + self.slot * 48
        self.global_pointer = 0x2d088 if channel == 3 else 0x2db88
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpu.mem_map(0, 0x58000, UC_PROT_READ | UC_PROT_EXEC)
        self.cpu.mem_write(0, window)
        for start, length in [(0x8000, 0x3000), (0x2d000, 0x2000), (PAYLOAD, 0x1000)]:
            self.cpu.mem_protect(start, length, UC_PROT_ALL)
        self.cpu.mem_map(HALT, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
        self.cpu.mem_map(BUS, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
        # Explicit runtime substitutions; packaged header/globals are not initialized.
        self.word(0xa008, routing.TABLE)
        self.word(self.plugin + 8, 0x9dd0)
        self.word(self.global_pointer, self.plugin)
        self.word(self.descriptor + 0x30, PAYLOAD)
        self.word(self.descriptor + 0x28, 0x51000)
        self.word(self.descriptor + 0x2c, 0x51004)
        self.cpu.mem_write(PAYLOAD, b'\xa5' * 64)
        self.word(STACK + 0x1c, 0xfeedface)
        self.events = []
        self.allowed = []
        self.steps = 0
        self.phases = []
        self.cpu.hook_add(UC_HOOK_CODE, self.code)
        self.cpu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.memory)

    def word(self, address, value):
        self.cpu.mem_write(address, struct.pack('<I', value))

    @staticmethod
    def contains(address, size, spans):
        return any(start <= address and address + size <= end for start, end in spans)

    def code(self, cpu, pc, size, _):
        if not self.contains(pc, size, self.allowed):
            raise ValueError(f'Execution outside selected fragments: {pc:#x}')
        self.steps += 1
        if pc == 0x773a:
            if bytes(cpu.mem_read(pc, size)) != b'\xbf\xf3\x4f\x8f':
                raise ValueError('Expected the pinned DSB instruction before publish')
            self.events.append({'kind': 'barrier', 'instruction': 'dsb sy', 'pc': pc})

    def memory(self, cpu, access, address, size, value, _):
        pc = cpu.reg_read(UC_ARM_REG_PC)
        stack = self.contains(address, size, [(0x60000, 0x62000)])
        if access == UC_MEM_WRITE:
            if stack:
                return
            if self.contains(address, size, [(PAYLOAD, PAYLOAD + 64)]):
                kind = 'payload'
            elif size == 4 and address in (BUS + 0x20, BUS + 0x8c):
                kind = 'register'
            else:
                raise ValueError(f'Unexpected modeled write: {address:#x}')
            self.events.append({'kind': kind, 'pc': pc, 'address': address,
                                'size': size, 'value': value})
            return
        readable = [(0x7720, 0x77b0), (0x78fc, 0x7980),
                    (0x18220, 0x18270), (0x1e5a0, 0x1e6cc),
                    (0x9dd0, 0x9e30), (0xa008, 0xa00c),
                    (self.plugin, self.plugin + 48),
                    (self.descriptor, self.descriptor + 72),
                    (self.global_pointer, self.global_pointer + 4),
                    (0x2db94, 0x2db98), (BUS + 0x8c, BUS + 0x90)]
        if not stack and not self.contains(address, size, readable):
            raise ValueError(f'Unexpected modeled read (including payload/index): {address:#x}')

    def run(self, entry, stop, allowed, registers=()):
        self.allowed = allowed
        self.cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(UC_ARM_REG_LR, HALT | 1)
        for reg, value in registers:
            self.cpu.reg_write(reg, value)
        self.cpu.emu_start(entry | 1, stop, timeout=100000, count=10000)
        if self.cpu.reg_read(UC_ARM_REG_PC) != stop:
            raise ValueError('Fragment did not reach its bounded stop')
        self.phases.append({'entry': entry, 'stop': stop})

    def result(self):
        stores = [e for e in self.events if e['kind'] == 'payload']
        touched = {a - PAYLOAD for e in stores for a in range(e['address'], e['address'] + e['size'])}
        return {'channel': self.channel,
                'advertised_mlen': struct.unpack('<I', self.cpu.mem_read(self.descriptor + 56, 4))[0],
                'payload_bytes_written': len(touched),
                'payload_prefix': bytes(self.cpu.mem_read(PAYLOAD, max(touched) + 1 if touched else 0)).hex(),
                'payload_tail_unchanged': bytes(self.cpu.mem_read(PAYLOAD + 16, 48)) == b'\xa5' * 48,
                'doorbells': [e['value'] for e in self.events if e['kind'] == 'register' and e['address'] == BUS + 0x20],
                'modeled_runtime_state': {'channel_table': routing.TABLE,
                                          'plugin': self.plugin, 'acpm_ops': 0x9dd0,
                                          'plugin_global': self.global_pointer,
                                          'tx_payload': PAYLOAD,
                                          'forbidden_queue_index_addresses': [0x51000, 0x51004]},
                'queue_index_accesses': 0,  # Any such CPU access aborts in memory().
                'instructions': self.steps, 'phases': self.phases, 'events': self.events}


def replay(window):
    cases = {}
    model = Model(window, 3)
    model.word(BUS + 0x8c, 0xabcd1234)
    model.run(0x18250, 0x18262, [(0x18250, 0x18262)] + PUBLISH,
              [(UC_ARM_REG_R4, BUS + 0x8c)])
    cases['dvfs_completion'] = model.result()

    model = Model(window, 5)
    model.word(0x2db94, 0x88776655)
    model.run(0x1e5ba, 0x1e5de, [(0x1e5ba, 0x1e5de)] + GET + PUBLISH,
              [(UC_ARM_REG_R4, model.global_pointer),
               (UC_ARM_REG_R5, 0x12340000), (UC_ARM_REG_R9, 0x55)])
    cases['fvp_extra5'] = model.result()

    model = Model(window, 6)
    model.run(0x78fc, HALT, GET, [(UC_ARM_REG_R0, 6), (UC_ARM_REG_R1, STACK + 0x1c)])
    if model.cpu.reg_read(UC_ARM_REG_R0) != PAYLOAD:
        raise ValueError('Actual destination helper did not return modeled TX base')
    model.word(STACK + 0xc, 0x11223344)
    model.word(STACK + 0x28, 0x55667788)
    model.run(0x1e5a0, 0x1e5b2, [(0x1e5a0, 0x1e5b2)],
              [(UC_ARM_REG_R5, 0x12340000), (UC_ARM_REG_R9, 0x55),
               (UC_ARM_REG_R8, 0x99aabbcc)])
    model.run(0x7720, HALT, PUBLISH, [(UC_ARM_REG_R0, 6), (UC_ARM_REG_R1, 0xfeedface)])
    cases['fvp_response6'] = model.result()
    return cases


def gate(window, magic):
    model = Model(window, 3)
    model.word(BUS + 0x8c, magic)
    stop = 0x18234 if magic == 0xabcd1234 else HALT
    model.run(0x18220, stop, [(0x18220, 0x18234)])
    result = model.result()
    result['reached_control_boundary'] = model.cpu.reg_read(UC_ARM_REG_PC) == 0x18234
    result['first_control_arguments'] = ([model.cpu.reg_read(UC_ARM_REG_R0),
                                          model.cpu.reg_read(UC_ARM_REG_R1)]
                                         if result['reached_control_boundary'] else None)
    return result


def extra_condition(window, bank, request_field):
    if type(bank) is not int or bank not in BANKS or type(request_field) is not int or not 0 <= request_field <= 0xffff:
        raise ValueError('Expected a supported bank and the already-extracted low16 request field')
    model = Model(window, 5)
    stop = 0x1e5a0 if bank == 0 else 0x1e4e2
    model.run(0x1e4de, stop, [(0x1e4de, 0x1e4e2)], [(UC_ARM_REG_R7, bank)])
    if bank != 0:
        model.word(STACK + 0x10, request_field)
        stop = 0x1e5ba if request_field == 0 else 0x1e4f8
        model.run(0x1e4f2, stop, [(0x1e4f2, 0x1e4f8)])
    return {'modeled_bank': bank, 'extracted_request_field': request_field,
            'extra5_reached': model.cpu.reg_read(UC_ARM_REG_PC) == 0x1e5ba,
            'phases': model.phases, 'instructions': model.steps}


def describe(path):
    # Retain stage50's capture/provenance cross-check, then validate the full bundle once more.
    routing.describe(path)
    image = routing.load_image(path)
    window = image[routing.BASE:routing.BASE + 0x58000]
    return {'scope': 'packaged producer fragments with explicit modeled state, not complete handlers',
            'bundle_sha256': routing.BUNDLE_SHA, 'full_handler_executed': False,
            'activation_ready': False, 'installed_binary_match_proven': False,
            'hardware_control_calls_executed': False,
            'limits': ['All register accesses target synthetic emulator storage, never hardware.',
                       'DVFS completion omits the four preceding control calls.',
                       'FVP extra5 requires non-AP bank and low16 request word0 equal zero.',
                       'AP response6 replays destination, format and publish as separate fragments; logging is omitted.',
                       'No trigger, AP consumer, coherence, hardware barrier effect or lifetime is qualified.'],
            'cases': replay(window),
            'dvfs_gates': [gate(window, magic) for magic in (0, 0xffffffff, 0x1234abcd, 0xabcd1234)],
            'extra5_conditions': [extra_condition(window, bank, value)
                                  for bank in BANKS for value in (0, 1, 0xffff)]}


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
