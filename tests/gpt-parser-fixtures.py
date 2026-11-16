"""Synthetic fixture checks; the Linux parser itself is exercised in C below."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import platform
from pathlib import Path
import shlex
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib

sys.dont_write_bytecode = True

parser = argparse.ArgumentParser()
parser.add_argument('--kernel', type=Path, required=True)
parser.add_argument('--evidence', type=Path)
binary_options = parser.add_mutually_exclusive_group()
binary_options.add_argument('--binary-output', type=Path)
binary_options.add_argument('--parser', type=Path)
args = parser.parse_args()
for destination in (args.binary_output, args.evidence):
    if destination and (destination.exists() or destination.is_symlink()):
        raise FileExistsError(f'Refusing existing output: {destination}')
root = Path(__file__).resolve().parents[1]
generator = root / 'tools/shiba_gpt_fixtures.py'
assert generator.is_file(), 'Missing synthetic-only GPT fixture generator'
spec = importlib.util.spec_from_file_location('shiba_gpt_fixtures', generator)
fixtures = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fixtures
spec.loader.exec_module(fixtures)

profiles = ((4096, 34), (4096, 128), (512, 128))
for block_size, entries in profiles:
    fixture = fixtures.make_fixture(block_size=block_size, entry_count=entries)
    assert fixture.image == fixtures.make_fixture(block_size=block_size, entry_count=entries).image
    assert len(fixture.image) == 256 * block_size <= 1048576
    assert fixture.image[510:512] == b'\x55\xaa'
    assert struct.unpack_from('<II', fixture.image, 454) == (1, len(fixture.image) // 512 - 1)
    for location, table_location in ((1, 2), (255, 255 - 16384 // block_size)):
        header = fixture.image[location * block_size:location * block_size + 92]
        assert header[:8] == b'EFI PART'
        assert uuid.UUID(bytes_le=header[56:72]) == uuid.UUID('11111111-2222-4333-8444-555555555555')
        assert struct.unpack_from('<Q', header, 24)[0] == location
        assert struct.unpack_from('<QII', header, 72) == (table_location, entries, 128)
        zero_crc = header[:16] + bytes(4) + header[20:]
        assert zlib.crc32(zero_crc) == struct.unpack_from('<I', header, 16)[0]
        table = fixture.image[table_location * block_size:table_location * block_size + entries * 128]
        assert zlib.crc32(table) == struct.unpack_from('<I', header, 88)[0]
    assert len(fixture.partitions) == min(entries, 35)
    assert fixture.partitions[-1].number == (34 if entries == 34 else 35)
    assert fixture.partitions[-1].name == ('synthetic-userdata' if entries == 34 else 'synthetic-root')
    assert all(part.start_lba <= part.end_lba < 255 - 16384 // block_size for part in fixture.partitions)

invalid_profiles = ({'block_size': 1024}, {'entry_count': 35}, {'block_size': '/dev/forbidden'},
                    {'damage': '/dev/forbidden'})
for options in invalid_profiles:
    try:
        fixtures.make_fixture(**options)
    except (TypeError, ValueError):
        pass
    else:
        raise AssertionError(('Unbounded or unsupported fixture profile accepted', options))

source_hashes = {
    'efi.c': 'b348acd18893a9839da2f9f0ee9ddaf380be519fb9dbfc62803229ce4be96576',
    'efi.h': '084577fc455f7ca39b557ae31bf26568e37352ae5ab2155afb4794637cddce20',
}
adapted = {}
source_records = {}
for name, expected in source_hashes.items():
    raw = (args.kernel / 'block/partitions' / name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == expected, ('Pinned parser source differs', name)
    lines = raw.splitlines(keepends=True)
    includes = [line for line in lines if line.startswith(b'#include ')]
    assert len(includes) == 7, (name, includes)
    adapted[name] = b''.join(line for line in lines if not line.startswith(b'#include ')).decode()
    source_records[name] = {'sha256': expected, 'include_lines_removed': [line.decode().rstrip('\n') for line in includes],
                            'remaining_bytes_sha256': hashlib.sha256(adapted[name].encode()).hexdigest()}
harness = root / 'tests/gpt-linux-parser.c'
shim = root / 'tests/gpt-parser-kernel-shim.h'
assert harness.is_file() and shim.is_file(), 'Missing actual Linux EFI parser RAM harness'
translation = harness.read_text()
for name, marker in (('efi.h', '/* ACTUAL_EFI_HEADER */'), ('efi.c', '/* ACTUAL_EFI_PARSER */')):
    assert translation.count(marker) == 1
    translation = translation.replace(marker, adapted[name])
translation = '\n'.join(f'#define GPT_{name[4].upper()}_SHA256 "{value}"' for name, value in source_hashes.items()) + '\n' + translation

damages = ('healthy', 'bad-primary-header', 'bad-primary-table', 'bad-backup-header', 'bad-backup-table',
           'both-bad-headers', 'both-bad-tables', 'bad-pmbr', 'different-tables', 'bad-geometry',
           'out-of-range-tables', 'oversized-tables')
refuse_both = {'both-bad-headers', 'both-bad-tables', 'bad-geometry', 'out-of-range-tables', 'oversized-tables'}


def invoke(binary, fixture, force):
    proc = subprocess.run([str(binary), str(fixture.block_size), str(int(force))],
                          input=fixture.image, capture_output=True, timeout=10)
    assert proc.returncode == 0 and proc.stderr == b'', (proc.returncode, proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


def check_result(fixture, damage, force, result):
    accepted = damage not in refuse_both and (force or damage not in {'bad-primary-header', 'bad-primary-table', 'bad-pmbr'})
    selected = (255 if damage.startswith('bad-primary-') else 1) if accepted else None
    assert result['result'] == int(accepted) and result['selected_header_lba'] == selected, (damage, force, result)
    assert result['capacity_512_sectors'] == len(fixture.image) // 512
    reads = result['partition_reads']
    assert result['selection_reads'] == reads
    assert result['input_unchanged'] and result['live_allocations'] == 0
    assert result['out_of_bounds_reads'] == result['read_limit_hits'] == result['allocation_denials'] == 0
    assert result['peak_allocation_bytes'] <= 65536 and len(reads) < 256
    assert not result['bad_publication'] and not result['log_truncated']
    assert all(0 <= sector < len(fixture.image) // 512 for sector in reads)
    assert result['efi_c_sha256'] == source_hashes['efi.c']
    assert result['efi_h_sha256'] == source_hashes['efi.h']
    factor = fixture.block_size // 512
    if force:
        assert 0 not in reads, 'The actual force_gpt path bypasses PMBR reading'
    elif damage == 'bad-pmbr':
        assert reads == [0]
    if damage.startswith('bad-primary-') and not force:
        assert 255 * factor not in reads, 'An invalid primary must not discover backup without gpt'
    if accepted:
        assert 1 * factor in reads and 255 * factor in reads
        assert len(result['partitions']) == len(fixture.partitions)
        for actual, expected in zip(result['partitions'], fixture.partitions):
            assert actual == {'number': expected.number,
                              'start_512_sectors': expected.start_lba * factor,
                              'size_512_sectors': (expected.end_lba - expected.start_lba + 1) * factor,
                              'name': expected.name, 'uuid': expected.unique_guid}, (damage, actual, expected)
    else:
        assert result['partitions'] == []
    if damage.startswith('bad-primary-') and force:
        assert 'Primary GPT is invalid, using alternate GPT.' in result['warnings']
    if damage.startswith('bad-backup-'):
        assert 'Alternate GPT is invalid, using primary GPT.' in result['warnings']
    if damage == 'different-tables':
        assert "partition_entry_array_crc32 values don't match" in result['warnings']
        assert 'Use GNU Parted to correct GPT errors.' in result['warnings']


with tempfile.TemporaryDirectory(prefix='gpt-linux-parser-') as temporary:
    directory = Path(temporary)
    unit = directory / 'actual.c'
    unit.write_text(translation)
    binary = args.parser or directory / 'parser'
    compiler_command = None
    compiler_target = None
    if not args.parser:
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler:
            raise ValueError('CC must name a native compiler')
        compiler_target = subprocess.check_output([*compiler, '-dumpmachine'], text=True, timeout=10).strip()
        aliases = {'amd64': 'x86_64', 'arm64': 'aarch64'}
        host_arch = platform.machine().lower()
        target_arch = compiler_target.split('-')[0].lower()
        if aliases.get(target_arch, target_arch) != aliases.get(host_arch, host_arch):
            raise ValueError(f'Refusing non-native compiler target: {compiler_target}')
        # Keep kernel packed-member statements intact; UBSan still checks the
        # actual accesses. Both table base allocation and 128-byte entries are aligned.
        compiler_command = [*compiler, '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                            '-Wno-sign-compare', '-Wno-unused-parameter', '-Wno-address-of-packed-member',
                            '-fsanitize=undefined', '-fno-sanitize-recover=undefined', '-I', str(shim.parent),
                            str(unit), '-o', str(binary)]
        subprocess.run(compiler_command, check=True, timeout=30)
    assert binary.is_file(), 'Parser must be an existing regular executable'
    outcomes = []
    profile_observations = []
    max_read_count = max_peak_allocation = 0
    for block_size, entries in profiles:
        for damage in damages if block_size == 4096 else ('healthy',):
            fixture = fixtures.make_fixture(block_size=block_size, entry_count=entries, damage=damage)
            for force in (False, True):
                result = invoke(binary, fixture, force)
                check_result(fixture, damage, force, result)
                max_read_count = max(max_read_count, len(result['partition_reads']))
                max_peak_allocation = max(max_peak_allocation, result['peak_allocation_bytes'])
                if damage == 'healthy' and not force:
                    root_output = next((part for part in result['partitions'] if part['number'] == 35), None)
                    profile_observations.append({'logical_block_size': block_size, 'entries': entries,
                                                 'partition_35_output': root_output})
                outcomes.append({'block_size': block_size, 'entries': entries, 'case': damage, 'force_gpt': force,
                                 'result': result['result'], 'selected_header_lba': result['selected_header_lba'],
                                 'partitions': len(result['partitions']), 'reads_512_sectors': len(result['partition_reads'])})

    recovery = fixtures.make_fixture(damage='bad-primary-header')
    missing_force_result = invoke(binary, recovery, False)
    assert missing_force_result['result'] == 0 and missing_force_result['partitions'] == []
    try:
        check_result(recovery, 'bad-primary-header', True, missing_force_result)
    except AssertionError:
        force_regression_caught = True
    else:
        raise AssertionError('A missing gpt option was not detected by the recovery assertion')

    healthy = fixtures.make_fixture()
    wrong_cohort = bytearray(healthy.image)
    wrong_cohort[4096 + 56] ^= 1
    frontend_cases = ((['4096', '0'], b''), (['4096', '0'], healthy.image[:-512]),
                      (['4096', '0'], healthy.image + b'\0'), (['4096', '0'], bytes(wrong_cohort)),
                      (['/dev/forbidden', '0'], b''), (['4096', '2'], b''))
    for arguments, data in frontend_cases:
        refused = subprocess.run([str(binary), *arguments], input=data,
                                 capture_output=True, timeout=10)
        assert refused.returncode == 64 and refused.stdout == b'', (arguments, refused)
    with tempfile.TemporaryFile() as regular:
        regular.write(healthy.image)
        regular.seek(0)
        refused = subprocess.run([str(binary), '4096', '0'], stdin=regular,
                                 capture_output=True, timeout=10)
        assert refused.returncode == 64 and refused.stdout == b'' and regular.tell() == 0

    binary_bytes = binary.read_bytes()
    if args.binary_output:
        descriptor = os.open(args.binary_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755)
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(binary_bytes)
        assert args.binary_output.read_bytes() == binary_bytes
    report = {'fixture_profiles': len(profiles), 'invalid_profiles': len(invalid_profiles), 'synthetic_only': True,
              'actual_linux_parser_cases': len(outcomes), 'frontend_refusals': len(frontend_cases) + 1,
              'missing_force_regression_caught': force_regression_caught,
              'missing_force_control': {'expected_force': True, 'delivered_force': False,
                                        'observed_result': missing_force_result['result'],
                                        'observed_partitions': len(missing_force_result['partitions'])},
              'kernel_commit': '2f4e509e7de57bdc30f55d68fb8fd2c6267e1cd0',
              'kernel_sources': source_records, 'parser_binary_sha256': hashlib.sha256(binary_bytes).hexdigest(),
              'translation_unit_sha256': hashlib.sha256(translation.encode()).hexdigest(),
              'shim_sha256': hashlib.sha256(shim.read_bytes()).hexdigest(),
              'generator_sha256': hashlib.sha256(generator.read_bytes()).hexdigest(),
              'harness_sha256': hashlib.sha256(harness.read_bytes()).hexdigest(),
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'compiler_command': compiler_command, 'compiler_target': compiler_target, 'machine': platform.machine(),
              'checked_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'cases': outcomes,
              'profile_observations': profile_observations,
              'bounds': {'max_image_bytes': 1048576, 'read_limit_per_pass': 256,
                         'max_observed_reads_per_pass': max_read_count, 'allocation_request_cap_bytes': 1048576,
                         'max_observed_live_allocation_bytes': max_peak_allocation},
              'limits': 'Whole pinned parser/header except includes; RAM reads, allocator, CRC32/endian/GUID helpers, logs, partition ABI and gpt option delivery adapted. alternative_gpt_sector callback is NULL. Two actual parser passes per case. Input feed deadline is enforced by the runner. No target kernel/hardware boot, block device, namespace, mount, loop, network or device write. Acceptance is parser selection, not a GPT integrity/repair policy.'}
    if args.evidence:
        descriptor = os.open(args.evidence, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write('\n')
    print(json.dumps(report))
