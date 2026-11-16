#!/usr/bin/env python3
"""Replay bounded consumers from one public ABL image in synthetic host RAM.

No device, physical MMIO, installed-firmware match, reset or retention guarantee
is provided. GBMS, reset-word, lock and secure-monitor boundaries are injected.
"""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import struct

from unicorn import (Uc, UcError, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn import arm64_const as reg

from acpm_firmware_routing import load_image, BUNDLE_SHA, BUNDLE_BYTES

ABL_OFFSET = 615424
ABL_BYTES = 1855488
ABL_SHA = '909d80150f909f9f67c044f9340dd4584783707e40e15f8d576b8ceed62fa59e'
BUNDLE_PIN = '09fb2088639bc034dcd20df38f8f51fe57124900f9bd765ca8dcce708dcdc7ef'
PMU_ALIAS = 0xffffffff15460810
PMU_PHYSICAL = 0x15460810
FIRST_CALL = 0x2f188c
STACK = 0x400000
HALT = 0x500000
RANGES = ((0xcc04, 0xcd2c), (0x12478, 0x12484), (0x124b8, 0x12574),
          (0x14e7c, 0x14f50), (0x1c02c, 0x1c0b4))
ENTRIES = {'read': (0xcc04, 0), 'classify': (0x12514, 0),
           'set_bootloader': (0x124b8, 1), 'set_normal': (0x124b8, 0),
           'compare_bootloader': (0x12478, 0), 'main_route': (0x1c02c, 0)}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load_abl(path):
    path = Path(path)
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_size != BUNDLE_BYTES:
        raise ValueError('Only the bounded public bootloader regular file is accepted')
    bundle = load_image(path)
    if len(bundle) != 18663032 or sha(bundle) != BUNDLE_PIN or BUNDLE_SHA != BUNDLE_PIN:
        raise ValueError('Public bootloader provenance differs')
    # Fixed FBPK v2: 0x70-byte header; 17 0x68-byte records. Offsets/sizes
    # are u64 at +0x50/+0x58; each fixed name occupies bytes +4..+0x4f.
    if (bundle[:4] != b'FBPK' or struct.unpack_from('<III', bundle, 4) != (2, 0x70, 0x68) or
            struct.unpack_from('<III', bundle, 0x64) != (512, 17, len(bundle))):
        raise ValueError('Pinned FBPK header differs')
    entries = []
    for index in range(17):
        entry = bundle[0x70 + index * 0x68:0x70 + (index + 1) * 0x68]
        name = entry[4:0x50].split(b'\0', 1)[0].decode('ascii')
        offset, size = struct.unpack_from('<QQ', entry, 0x50)
        if offset % 512 or not size or offset < 0x800 or offset + size > len(bundle):
            raise ValueError('FBPK entry escapes its bounded public bundle')
        entries.append((name, offset, size))
    found = [entry for entry in entries if entry[0] == 'abl']
    if found != [('abl', ABL_OFFSET, ABL_BYTES)]:
        raise ValueError('ABL entry identity differs')
    abl = bundle[ABL_OFFSET:ABL_OFFSET + ABL_BYTES]
    if sha(abl) != ABL_SHA:
        raise ValueError('ABL slice digest differs')
    return abl


def replay(abl, *, pmu, rsbm, reset_word, operations=('read',),
           instruction_limit=1024, smc_status=0, rsbm_write_status=0, rsbm_read_status=0):
    """Execute exact instructions; no supplied integer is a measured device state."""
    if not isinstance(abl, bytes) or len(abl) != ABL_BYTES or sha(abl) != ABL_SHA:
        raise ValueError('Only the exact unmodified public ABL bytes may execute')
    if any(type(value) is not int or not 0 <= value <= 0xffffffff
           for value in (pmu, rsbm, reset_word, smc_status, rsbm_write_status, rsbm_read_status)):
        raise ValueError('Synthetic register/status inputs must be u32 integers')
    if (not isinstance(operations, tuple) or not 1 <= len(operations) <= 8 or
            any(type(item) is not str or item not in ENTRIES for item in operations) or type(instruction_limit) is not int or
            not 1 <= instruction_limit <= 1024):
        raise ValueError('Operation or instruction budget is outside the fixed replay boundary')
    machine = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    machine.mem_map(0, 0x1c5000, UC_PROT_READ | UC_PROT_EXEC)
    machine.mem_write(0, abl)
    machine.mem_map(0x2f1000, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
    machine.mem_map(0x2f4000, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
    machine.mem_map(STACK, 0x10000, UC_PROT_READ | UC_PROT_WRITE)
    machine.mem_map(HALT, 0x1000, UC_PROT_READ | UC_PROT_EXEC)
    machine.mem_map(PMU_ALIAS & ~0xfff, 0x1000, UC_PROT_READ)
    machine.mem_write(PMU_ALIAS, struct.pack('<I', pmu))
    state = {'rsbm': rsbm, 'lock': 0, 'events': [], 'instructions': 0, 'branches': 0,
             'read_bytes': 0, 'operation': None, 'classified_mode': None}
    traces = []

    def returning(value=0):
        machine.reg_write(reg.UC_ARM64_REG_X0, value)
        machine.reg_write(reg.UC_ARM64_REG_PC, machine.reg_read(reg.UC_ARM64_REG_LR))

    def code(emu, pc, size, _):
        state['instructions'] += 1
        if size != 4:
            raise ValueError('Unexpected instruction width')
        terminals = ({0x12484, 0x12490} if state['operation'] == 'compare_bootloader' else
                     {0x1c25c, 0x1c324} if state['operation'] == 'main_route' else set())
        if pc in terminals:
            emu.emu_stop()
            return
        if pc == 0x1c030:
            state['classified_mode'] = emu.reg_read(reg.UC_ARM64_REG_W0)
        if pc == 0x40058:
            if state['lock']:
                raise ValueError('Unexpected nested modeled lock')
            state['lock'] = 1
            returning()
            return
        if pc == 0x40154:
            if state['lock'] != 1:
                raise ValueError('Modeled unlock is unbalanced')
            state['lock'] = 0
            returning()
            return
        if pc == 0x5550:
            state['events'].append({'kind': 'synthetic_rsbm_read', 'value': state['rsbm'], 'status': rsbm_read_status})
            returning(0 if rsbm_read_status else state['rsbm'])
            return
        if pc == 0x54d8:
            value = emu.reg_read(reg.UC_ARM64_REG_W0)
            state['events'].append({'kind': 'synthetic_rsbm_write', 'value': value, 'status': rsbm_write_status})
            if not rsbm_write_status:
                state['rsbm'] = value
            returning(rsbm_write_status)
            return
        if pc == 0x15304:
            state['events'].append({'kind': 'synthetic_reset_word', 'value': reset_word})
            returning(reset_word)
            return
        if pc == 0x10cac:
            state['events'].append({'kind': 'synthetic_error_log'})
            returning()
            return
        if pc == 0x54ca4:
            if (emu.reg_read(reg.UC_ARM64_REG_X0), emu.reg_read(reg.UC_ARM64_REG_W1)) != (0x12e85c, 1):
                raise ValueError('Main fragment escaped the fixed bootloader property call')
            state['events'].append({'kind': 'synthetic_property', 'name': 'reboot bootloader', 'value': 1})
            returning()
            return
        if pc == 0x4f44:
            state['events'].append({'kind': 'synthetic_environment_4f44', 'value': 0})
            returning()
            return
        if not any(start <= pc < end for start, end in RANGES):
            raise ValueError('Execution escaped the fixed consumer code regions: ' + hex(pc))
        word = struct.unpack_from('<I', abl, pc)[0]
        if (word & 0x7c000000) == 0x14000000 or (word & 0xff000010) == 0x54000000 or (
                word & 0x7e000000) in (0x34000000, 0x36000000) or (
                word & 0xfffffc1f) == 0xd61f0000 or word == 0xd65f03c0:
            state['branches'] += 1
            if state['branches'] > 256:
                raise ValueError('Consumer branch budget exhausted')
        if pc == 0x14f04:
            values = tuple(emu.reg_read(register) for register in (
                reg.UC_ARM64_REG_X0, reg.UC_ARM64_REG_X1, reg.UC_ARM64_REG_X2, reg.UC_ARM64_REG_X3))
            if values[:3] != (0x82000504, PMU_PHYSICAL, 1) or values[3] > 0xffffffff:
                raise ValueError('Secure-monitor request escaped the fixed SYSIP write')
            state['events'].append({'kind': 'synthetic_smc_write', 'address': values[1],
                                    'value': values[3], 'status': smc_status})
            if not smc_status:
                emu.mem_write(PMU_ALIAS, struct.pack('<I', values[3]))
            emu.reg_write(reg.UC_ARM64_REG_X0, smc_status)
            emu.reg_write(reg.UC_ARM64_REG_PC, pc + 4)

    def write(emu, access, address, size, value, _):
        if not ((STACK <= address and address + size <= STACK + 0x10000) or
                (address in (FIRST_CALL, 0x2f4149) and size == 1)):
            raise ValueError('Actual instruction store escaped synthetic stack/first-call RAM')

    def read(emu, access, address, size, value, _):
        state['read_bytes'] += size
        windows = ((STACK, STACK + 0x10000), (0x1bc878, 0x1bc880),
                   (0x140b90, 0x140bc4), (0x14186e, 0x141872),
                   (FIRST_CALL, FIRST_CALL + 1), (0x2f4149, 0x2f414a), (PMU_ALIAS, PMU_ALIAS + 4))
        if state['read_bytes'] > 4096 or not any(start <= address and address + size <= end
                                                for start, end in windows):
            raise ValueError('Actual instruction read escaped fixed synthetic data windows/budget')

    machine.hook_add(UC_HOOK_CODE, code)
    machine.hook_add(UC_HOOK_MEM_WRITE, write)
    machine.hook_add(UC_HOOK_MEM_READ, read)
    for operation in operations:
        state['instructions'] = state['branches'] = state['read_bytes'] = 0
        state['operation'] = operation
        state['classified_mode'] = None
        for index in range(31):
            machine.reg_write(getattr(reg, 'UC_ARM64_REG_X' + str(index)), 0)
        machine.reg_write(reg.UC_ARM64_REG_SP, STACK + 0xff00)
        machine.reg_write(reg.UC_ARM64_REG_LR, HALT)
        entry, argument = ENTRIES[operation]
        machine.reg_write(reg.UC_ARM64_REG_W0, argument)
        try:
            machine.emu_start(entry, HALT, timeout=100000, count=instruction_limit)
        except UcError as error:
            raise ValueError('Isolated consumer emulation failed') from error
        pc = machine.reg_read(reg.UC_ARM64_REG_PC)
        terminal = ({0x12484, 0x12490} if operation == 'compare_bootloader' else
                    {0x1c25c, 0x1c324} if operation == 'main_route' else {HALT})
        if pc not in terminal or state['lock']:
            raise ValueError('Consumer did not return within its instruction/lock budget')
        trace = {'operation': operation, 'value': machine.reg_read(reg.UC_ARM64_REG_W0),
                 'instructions': state['instructions'], 'branches': state['branches'],
                 'read_bytes': state['read_bytes'], 'terminal_pc': pc}
        if operation == 'compare_bootloader':
            trace['full_word_equal_fc'] = pc == 0x12484
        if operation == 'main_route':
            trace.update(classified_mode=state['classified_mode'],
                         route='fastboot-latched' if pc == 0x1c25c else 'other-route')
        traces.append(trace)
    return {'operations': traces, 'events': state['events'],
            'final_pmu': struct.unpack('<I', machine.mem_read(PMU_ALIAS, 4))[0],
            'final_rsbm': state['rsbm'], 'first_call_flag': machine.mem_read(FIRST_CALL, 1)[0],
            'hardware_proven': False, 'retention_proven': False}


def describe(abl):
    """Fixed examples and source map, not an arbitrary firmware executor."""
    cases = {}
    for name, pmu, rsbm, reset_word, status in (
        ('pmu_bootloader_mask1', 0xfc, 0, 1, 0),
        ('rsbm_import_mask0', 0, 0x800000fc, 0, 0),
        ('rsbm_import_blocked_mask1', 0, 0x800000fc, 1, 0),
        ('pending_normal_overrides_pmu_mask0', 0xfc, 0x80000000, 0, 0),
        ('pending_normal_blocked_mask1', 0xfc, 0x80000000, 1, 0),
        ('full_word_not_low_byte', 0x10000fc, 0, 1, 0),
        ('failed_clear_keeps_pmu', 0xfc, 0, 1, 1),
    ):
        cases[name] = replay(abl, pmu=pmu, rsbm=rsbm, reset_word=reset_word,
                             operations=('main_route',), smc_status=status)
    return {
        'kind': 'shiba-bootloader-reboot-offline-v1',
        'bundle': {'bytes': 18663032, 'sha256': BUNDLE_PIN, 'format': 'FBPK v2'},
        'abl': {'bundle_offset': ABL_OFFSET, 'bytes': ABL_BYTES, 'sha256': ABL_SHA},
        'mapping': {'synthetic_image_base': 0, 'pc_equals_abl_file_offset': True,
                    'bundle_file_offset': '615424 + ABL-relative offset',
                    'physical_runtime_load_base_proven': False,
                    'pmu_direct_read_alias': PMU_ALIAS, 'smc_physical_address': PMU_PHYSICAL,
                    'first_call_flag_offset': FIRST_CALL},
        'code_regions': [{'start': start, 'end_exclusive': end, 'sha256': sha(abl[start:end])}
                         for start, end in RANGES],
        'data_regions': [{'start': start, 'end_exclusive': end, 'sha256': sha(abl[start:end])}
                         for start, end in ((0x140b90, 0x140bc4), (0x14186e, 0x141872))],
        'synthetic_boundaries': {'0x40058/0x40154': 'balanced mutex calls',
                                 '0x5550': 'GBMS RSBM read wrapper, including failure-to-zero behavior',
                                 '0x54d8': 'GBMS RSBM write wrapper',
                                 '0x15304': 'reset word returned by platform-dependent helper',
                                 '0x14f04': 'SMC 0x82000504 op 1, address 0x15460810 only',
                                 '0x10cac': 'error logger',
                                 '0x54ca4': 'bootloader property call',
                                 '0x4f44': 'environment value unrelated to the retained w24 latch'},
        'budgets': {'operations': 8, 'instruction_hooks_per_operation': 1024,
                     'branches_per_operation': 256, 'read_bytes_per_operation': 4096,
                     'stack_bytes': 65536, 'emulator_timeout_microseconds': 100000},
        'cases': cases, 'hardware_proven': False, 'retention_proven': False,
        'limits': [
            'Every PMU, RSBM, reset-word and backend status input is synthetic host RAM.',
            'PCs are ABL-relative offsets; uniform base zero preserves PC-relative addressing. Actual runtime load base is not inferred.',
            'Actual selector, classifier, mode table, setter, secure-writer setup and post-BCB main fragment execute unchanged.',
            'The GBMS/reset/mutex/environment boundaries and SMC response are modeled; their hardware implementations are not executed.',
            'The reset-word mask is numeric 0x81; no live reset class, platform helper branch or bit-7 meaning is inferred.',
            'Main replay starts after BCB handling, with w24 initially zero, and stops at the selected branch target. USB/Fastboot server and full ABL do not execute.',
            'Fastbootd/rescue main paths leave the bounded fragment for BCB handling and refuse; only their isolated numeric classification is replayed.',
            'Instruction counters include code-hook entries at modeled boundaries and terminal sites.',
            'The full-word comparison fragment stops at its equal/not-equal continuation; its enclosing function is not executed.',
            'Code/return, branch, memory windows and byte budgets fail closed. No reset, retention, installed-binary match, power-loss or physical-write authority follows.',
            'The exact public bundle reuses saved signed-release provenance; no new cryptographic signature check or installed-firmware readback is performed.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootloader', type=Path, required=True)
    args = parser.parse_args()
    abl = load_abl(args.bootloader)
    print(json.dumps(describe(abl), sort_keys=True))


if __name__ == '__main__':
    main()
