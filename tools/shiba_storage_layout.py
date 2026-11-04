#!/usr/bin/env python3
"""Propose a Shiba storage split from captured geometry; never mutate a device."""

from pathlib import Path
import argparse
import json
import re

from shiba_storage_gpt import FORMAT_PROFILES, GPTError, parse_copies, read_snapshot


class LayoutError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise LayoutError(message)


def unsigned_integer(value, label, positive=False):
    require(type(value) is int and 0 <= value < 2**64,
            label + ' must be an unsigned integer')
    require(not positive or value > 0, label + ' must be positive')
    return value


def validate_geometry(inventory, assessment):
    require(isinstance(inventory, dict) and isinstance(assessment, dict),
            'Inventory and assessment must be objects')
    require(inventory.get('accepted') is True
            and assessment.get('read_only_pass') is True
            and assessment.get('all_62_android_partition_names_and_devices_match') is True,
            'Qualified read-only inventory and native assessment required')
    require(unsigned_integer(inventory.get('luns'), 'LUN count') == 4
            and unsigned_integer(inventory.get('partitions'), 'Partition count') == 62,
            'Expected four LUNs and 62 original partitions')
    disk_names = {'sda', 'sdb', 'sdc', 'sdd'}
    queues = assessment.get('lun_queue_geometry')
    require(isinstance(queues, dict) and set(queues) == disk_names,
            'Native geometry for all four LUNs required')
    for name, queue in queues.items():
        require(isinstance(queue, dict), 'Invalid native queue geometry')
        for field in ('logical_block_size', 'physical_block_size'):
            require(unsigned_integer(queue.get(field), name + '/' + field) == 4096,
                    'Expected the qualified 4096-byte native geometry')

    blocks = inventory.get('blocks')
    require(isinstance(blocks, list) and len(blocks) == 66,
            'Expected four disks and 62 partition records')
    disks, parts, labels, names = {}, [], {}, set()
    for item in blocks:
        require(isinstance(item, dict)
                and set(item) == {'name', 'ro', 'start512', 'size512', 'partname'},
                'Invalid block record fields')
        name, label = item['name'], item['partname']
        require(isinstance(name, str) and re.fullmatch(r'sd[a-d](?:[1-9][0-9]*)?', name),
                'Unexpected block node')
        require(name not in names, 'Duplicate block node')
        names.add(name)
        require(type(item['ro']) is int and item['ro'] == 1,
                'Capture must present every block device read-only')
        start = unsigned_integer(item['start512'], name + ' start')
        size = unsigned_integer(item['size512'], name + ' size', positive=True)
        require(start % 8 == 0 and size % 8 == 0,
                'Linux sector geometry is not aligned to native 4096-byte blocks')
        require(start + size < 2**64, 'Block extent overflows its representation')
        if name in disk_names:
            require(start == 0 and label == '-', 'Invalid disk record')
            disks[name] = item
        else:
            require(isinstance(label, str)
                    and re.fullmatch(r'[A-Za-z0-9_.-]{1,36}', label)
                    and label != '-', 'Invalid partition label')
            require(label not in labels, 'Duplicate partition label')
            labels[label] = item
            parts.append(item)
    require(set(disks) == disk_names and len(parts) == 62,
            'Missing native disk or original partition')
    for disk, parent in disks.items():
        # Native-4K headers and 128 entries reserve six prefix and five tail blocks.
        previous_end = 48
        for item in sorted((part for part in parts if part['name'][:3] == disk),
                           key=lambda part: part['start512']):
            end = item['start512'] + item['size512']
            require(item['start512'] >= previous_end, 'Partition overlap or header overlap')
            require(end <= parent['size512'] - 40,
                    'Partition overlaps the reserved backup GPT or disk end')
            previous_end = end

    userdata = labels.get('userdata')
    require(userdata is not None and userdata['name'] == 'sda34',
            'Expected the original userdata partition at sda34')
    data_end = userdata['start512'] + userdata['size512']
    require(disks['sda']['size512'] - data_end == 40,
            'Expected the captured five-native-block backup GPT reserve')
    require(all(part['name'] == 'sda34'
                or part['start512'] + part['size512'] <= userdata['start512']
                for part in parts if part['name'].startswith('sda')),
            'Userdata must be the final original LUN 0 partition')
    require('sda35' not in names and 'nixos-root' not in labels,
            'Proposed Linux entry is already present')
    return blocks, userdata


def build_proposal(inventory, assessment, android_gib):
    require(type(android_gib) is int and android_gib in (16, 32),
            'Android allocation must be 16 or 32 GiB')
    blocks, userdata = validate_geometry(inventory, assessment)
    native_bytes = assessment['lun_queue_geometry']['sda']['logical_block_size']
    sectors_per_native_block = native_bytes // 512
    android_sectors = android_gib * 1024**3 // 512
    android_end = userdata['start512'] + android_sectors
    alignment_sectors = 1024**2 // 512
    linux_start = ((android_end + alignment_sectors - 1)
                   // alignment_sectors) * alignment_sectors
    linux_end = userdata['start512'] + userdata['size512']
    linux_sectors = linux_end - linux_start
    require(linux_sectors * 512 >= 8 * 1024**3,
            'The proposed Linux root has less than 8 GiB')
    return {
        'kind': 'shiba-storage-layout-proposal-v1',
        'device_mutation_allowed': False,
        'raw_gpt_verified': False,
        'android_userdata': {
            'name': userdata['name'],
            'partname': 'userdata',
            'start512': userdata['start512'],
            'size512': android_sectors,
        },
        'linux_root': {
            'name': 'sda35',
            'partname': 'nixos-root',
            'start512': linux_start,
            'size512': linux_sectors,
            'native_start_lba': linux_start // sectors_per_native_block,
            'native_blocks': linux_sectors // sectors_per_native_block,
            'bytes': linux_sectors * 512,
        },
        'alignment_gap_bytes': (linux_start - android_end) * 512,
        'preserved_partitions': [item for item in blocks
                                 if item['partname'] != '-'
                                 and item['name'] != userdata['name']],
        'blockers': [
            'Fresh CRC-verified primary and backup GPT headers and entries required.',
            'New root/GPT write policy and rollback require qualification.',
            'Android backup/reset and exact installation approval required.',
            'Controlled Android update procedure requires qualification.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--assessment', required=True, type=Path)
    parser.add_argument('--android-gib', type=int, default=32)
    parser.add_argument('--primary-gpt', type=Path)
    parser.add_argument('--backup-gpt', type=Path)
    parser.add_argument('--gpt-profile', choices=FORMAT_PROFILES, default='uefi-native-128')
    args = parser.parse_args()
    try:
        inventory = json.loads(args.inventory.read_bytes())
        proposal = build_proposal(inventory, json.loads(args.assessment.read_bytes()),
                                  args.android_gib)
        require((args.primary_gpt is None) == (args.backup_gpt is None),
                'GPT primary and backup snapshots must be supplied together')
        require(args.gpt_profile == 'uefi-native-128' or args.primary_gpt is not None,
                'The captured format profile requires both raw snapshots')
        if args.primary_gpt is not None:
            disk = next(item for item in inventory['blocks'] if item['name'] == 'sda')
            gpt = parse_copies(read_snapshot(args.primary_gpt, 6 * 4096),
                               read_snapshot(args.backup_gpt, 5 * 4096),
                               disk['size512'] // 8, profile=args.gpt_profile)
            actual = {f"sda{item['number']}": (item['partname'], item['first_lba'] * 8,
                      (item['last_lba'] - item['first_lba'] + 1) * 8)
                      for item in gpt['partitions']}
            expected = {item['name']: (item['partname'], item['start512'], item['size512'])
                        for item in inventory['blocks']
                        if item['name'].startswith('sda') and item['name'] != 'sda'}
            require(actual == expected, 'GPT does not match captured partition geometry')
            proposal['gpt'] = gpt
            proposal['raw_gpt_verified'] = True
            proposal['gpt_table_expansion_required'] = gpt['gpt_table_expansion_required']
            if gpt['gpt_table_expansion_required']:
                proposal['blockers'].append(
                    'The captured table declares only 34 entries; adding entry 35 requires '
                    'a separately qualified table expansion. Zero reserved padding is not a free entry.')
    except (LayoutError, GPTError, json.JSONDecodeError, UnicodeError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(proposal, indent=2))


if __name__ == '__main__':
    main()
