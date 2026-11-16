"""Independent public edge-span GPT fixtures; no device or real metadata input."""
import hashlib
import importlib.util
from pathlib import Path
import struct
import sys
import zlib

BLOCK = 4096
TOTAL = 62436352
TABLE = 16384
DECLARED = 34 * 128
HEADER = struct.Struct('<8sIIIIQQQQ16sQIII')
SEED_SHA256 = '3ecadc37dd83d534f38aac8ab7bfb11450848b24f5e12c2ee52de1527d4c2e14'


def _seed():
    path = Path(__file__).resolve().parents[1] / 'tools/shiba_gpt_fixtures.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != SEED_SHA256:
        raise ValueError('Public seed source pin differs')
    spec = importlib.util.spec_from_file_location('public_repair_seed', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.make_fixture(block_size=BLOCK, entry_count=34).image


def header(current, alternate, table_lba, table, disk):
    raw = bytearray(HEADER.pack(b'EFI PART', 0x10000, 92, 0, 0, current, alternate,
                               6, TOTAL - 6, disk, table_lba, 34, 128,
                               zlib.crc32(table[:DECLARED])))
    struct.pack_into('<I', raw, 16, zlib.crc32(raw))
    return raw + bytes(BLOCK - len(raw))


def base_pair():
    seed = _seed()
    table = bytearray(seed[2 * BLOCK:6 * BLOCK])
    struct.pack_into('<QQ', table, 33 * 128 + 32, 2449894, TOTAL - 6)
    table[33 * 128 + 56:34 * 128] = 'userdata'.encode('utf-16-le').ljust(72, b'\0')
    primary = bytearray(seed[:BLOCK])
    # The tiny public generator encodes a 512-sector PMBR size. The captured
    # Shiba profile explicitly requires the saturated value, not that convention.
    struct.pack_into('<I', primary, 446 + 12, 0xffffffff)
    disk = seed[BLOCK + 56:BLOCK + 72]
    primary += header(1, TOTAL - 1, 2, table, disk) + table
    backup = table + header(TOTAL - 1, 1, TOTAL - 5, table, disk)
    assert len(primary) == 24576 and len(backup) == 20480
    return bytes(primary), bytes(backup)


def crc_collision(table):
    """Forge a real equal CRC with a public attribute change and 32 patch bits."""
    result = bytearray(table)
    expected = zlib.crc32(result[:DECLARED])
    result[48] ^= 1
    patch_at = 128 + 48
    baseline = zlib.crc32(result[:DECLARED])
    basis = {}
    for index in range(32):
        changed = bytearray(result)
        changed[patch_at + index // 8] ^= 1 << (index % 8)
        value = zlib.crc32(changed[:DECLARED]) ^ baseline
        mask = 1 << index
        while value:
            pivot = value.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = (value, mask)
                break
            other, selected = basis[pivot]
            value ^= other
            mask ^= selected
    target, selected = expected ^ baseline, 0
    while target:
        pivot = target.bit_length() - 1
        value, mask = basis[pivot]
        target ^= value
        selected ^= mask
    for index in range(32):
        if selected & (1 << index):
            result[patch_at + index // 8] ^= 1 << (index % 8)
    assert bytes(result) != table and zlib.crc32(result[:DECLARED]) == expected
    return bytes(result)


def fix_header(span, role):
    offset = BLOCK if role == 1 else TABLE
    struct.pack_into('<I', span, offset + 16, 0)
    struct.pack_into('<I', span, offset + 16, zlib.crc32(span[offset:offset + 92]))


def fix_table(span, role, *, update_header=True):
    offset = BLOCK if role == 1 else TABLE
    table = 2 * BLOCK if role == 1 else 0
    struct.pack_into('<I', span, offset + 88, zlib.crc32(span[table:table + DECLARED]))
    if update_header:
        fix_header(span, role)


def crc_validity(span, role):
    offset = BLOCK if role == 1 else TABLE
    table = 2 * BLOCK if role == 1 else 0
    raw = bytearray(span[offset:offset + 92])
    stored = struct.unpack_from('<I', raw, 16)[0]
    struct.pack_into('<I', raw, 16, 0)
    return (zlib.crc32(raw) == stored,
            zlib.crc32(span[table:table + DECLARED]) == struct.unpack_from('<I', span, offset + 88)[0])


def fixtures():
    p, b = base_pair()
    assert crc_validity(p, 1) == crc_validity(b, 2) == (True, True)
    cases = []

    def add(name, role, accepted, primary=None, backup=None, archives=None):
        cases.append({'name': name, 'role': role, 'accepted': accepted,
                      'archives': archives or (p, b),
                      'live': (bytes(primary) if primary is not None else p,
                               bytes(backup) if backup is not None else b)})

    # Keep the initial two vertical slices first for the maintained legacy RED.
    damaged = bytearray(p)
    damaged[BLOCK + 16] ^= 1
    add('primary-header-crc', 1, 1, primary=damaged)
    damaged = bytearray(b)
    damaged[TABLE + 16] ^= 1
    add('backup-header-crc', 2, 1, backup=damaged)

    for role, original in ((1, p), (2, b)):
        h = BLOCK if role == 1 else TABLE
        t = 2 * BLOCK if role == 1 else 0

        def live(name, accepted, span):
            add(('primary-' if role == 1 else 'backup-') + name, role, accepted,
                primary=span if role == 1 else None, backup=span if role == 2 else None)

        changed = bytearray(original)
        changed[t] ^= 1
        live('table-crc-damage', 1, changed)
        changed[h + 16] ^= 1
        live('table-and-header-crc-damage', 1, changed)
        changed = bytearray(original)
        changed[h + 16] ^= 1
        changed[h + 88] ^= 1
        live('both-stored-crcs-damaged-original-table', 1, changed)

        # Independent valid components must refuse even if the other is bad.
        changed = bytearray(original)
        changed[t + 48] ^= 1
        fix_table(changed, role, update_header=False)
        assert crc_validity(changed, role) == (False, True)
        live('independent-valid-divergent-table-bad-header', 0, changed)
        changed = bytearray(original)
        changed[h + 88] ^= 1
        changed[t + 48] ^= 2
        fix_header(changed, role)
        assert crc_validity(changed, role) == (True, False)
        live('independent-valid-divergent-header-bad-table', 0, changed)
        changed = bytearray(original)
        changed[t + 48] ^= 1
        fix_table(changed, role)
        assert crc_validity(changed, role) == (True, True)
        live('both-components-valid-but-divergent', 0, changed)

        changed = bytearray(original)
        changed[t:t + TABLE] = crc_collision(original[t:t + TABLE])
        changed[h + 88] ^= 1
        assert crc_validity(changed, role) == (False, False)
        assert zlib.crc32(changed[t:t + DECLARED]) == zlib.crc32(original[t:t + DECLARED])
        live('real-crc-collision-with-damaged-stored-crc', 0, changed)

        for offset in (0, 8, 12, 20, 24, 32, 40, 48, 56, 72, 80, 84, 92, 4095):
            changed = bytearray(original)
            changed[h + offset] ^= 1
            live('non-crc-header-or-padding-' + str(offset), 0, changed)
        changed = bytearray(original)
        changed[t + DECLARED] ^= 1
        changed[h + 16] ^= 1
        live('reserved-table-envelope-damage', 0, changed)

    add('both-original-refuse-repair', 1, 0)
    bad_p, bad_b = bytearray(p), bytearray(b)
    bad_p[BLOCK + 16] ^= 1
    bad_b[TABLE + 16] ^= 1
    add('both-damaged-refuse', 1, 0, bad_p, bad_b)
    add('wrong-requested-backup-role', 2, 0, primary=bad_p)
    add('wrong-requested-primary-role', 1, 0, backup=bad_b)
    add('invalid-role-zero', 0, 0, primary=bad_p)
    add('invalid-role-three', 3, 0, primary=bad_p)
    for offset in (0, 510, 600, 4095):
        changed = bytearray(bad_p)
        changed[offset] ^= 1
        add('complete-pmbr-block-envelope-' + str(offset), 1, 0, primary=changed)

    # Digests are recomputed for these invalid archives, so C must validate
    # actual structure rather than mistake authentication for semantic validity.
    def archive_case(name, ap, ab):
        add('archive-' + name, 1, 0, ap, ab, archives=(bytes(ap), bytes(ab)))

    for name, offset, value in (('pmbr-signature', 510, 0), ('pmbr-hybrid', 446 + 16 + 4, 0x83),
                                ('pmbr-missing-protective', 446 + 4, 0)):
        ap = bytearray(p)
        ap[offset] = value
        archive_case(name, ap, b)
    ap = bytearray(p)
    struct.pack_into('<I', ap, 446 + 12, TOTAL - 1)
    archive_case('pmbr-not-saturated', ap, b)
    for role in (1, 2):
        ap, ab = bytearray(p), bytearray(b)
        target = ap if role == 1 else ab
        target[(BLOCK if role == 1 else TABLE) + 16] ^= 1
        archive_case('bad-header-crc-' + str(role), ap, ab)
        ap, ab = bytearray(p), bytearray(b)
        target = ap if role == 1 else ab
        target[(2 * BLOCK if role == 1 else 0)] ^= 1
        archive_case('bad-table-crc-' + str(role), ap, ab)
    for offset, value, width in ((8, 0x20000, 4), (12, 96, 4), (20, 1, 4), (24, 2, 8),
                                  (32, TOTAL - 2, 8), (40, 7, 8), (48, TOTAL - 7, 8),
                                  (72, 3, 8), (80, 128, 4), (84, 64, 4)):
        ap = bytearray(p)
        struct.pack_into('<I' if width == 4 else '<Q', ap, BLOCK + offset, value)
        fix_header(ap, 1)
        archive_case('valid-crc-wrong-header-' + str(offset), ap, b)
    for name, mutate in (
        ('zero-type', lambda table: table.__setitem__(slice(0, 16), bytes(16))),
        ('zero-identity', lambda table: table.__setitem__(slice(16, 32), bytes(16))),
        ('duplicate-identity', lambda table: table.__setitem__(slice(144, 160), table[16:32])),
        ('empty-name', lambda table: table.__setitem__(slice(56, 128), bytes(72))),
        ('duplicate-name', lambda table: table.__setitem__(slice(184, 256), table[56:128])),
        ('invalid-utf16', lambda table: table.__setitem__(57, 1)),
        ('overlap', lambda table: struct.pack_into('<Q', table, 128 + 32, 6)),
        ('out-of-range', lambda table: struct.pack_into('<Q', table, 40, TOTAL)),
        ('userdata-start', lambda table: struct.pack_into('<Q', table, 33 * 128 + 32, 2449895)),
        ('userdata-end', lambda table: struct.pack_into('<Q', table, 33 * 128 + 40, TOTAL - 7)),
        ('userdata-name', lambda table: table.__setitem__(33 * 128 + 56, ord('x'))),
        ('reserved-table', lambda table: table.__setitem__(DECLARED, 1)),
    ):
        ap, ab = bytearray(p), bytearray(b)
        table = bytearray(p[8192:])
        mutate(table)
        ap[8192:], ab[:TABLE] = table, table
        fix_table(ap, 1)
        fix_table(ab, 2)
        archive_case(name, ap, ab)
    ap = bytearray(p)
    ap[BLOCK + 56:BLOCK + 72] = bytes(16)
    fix_header(ap, 1)
    archive_case('zero-disk-identity', ap, b)
    ap = bytearray(p)
    ap[BLOCK + 56] ^= 1
    fix_header(ap, 1)
    archive_case('disk-identity-mirror-mismatch', ap, b)
    ap = bytearray(p)
    ap[8192 + 48] ^= 1
    fix_table(ap, 1)
    archive_case('valid-table-mirror-mismatch', ap, b)
    assert len(cases) <= 128
    return p, b, cases


def write_header(path):
    p, b, cases = fixtures()
    lines = ['/* Generated public synthetic data; Python struct/zlib is the CRC oracle. */',
             'struct repair_patch { unsigned area, offset, value; };',
             'struct repair_fixture {',
             '    const char *name; unsigned role, accepted;',
             '    const struct repair_patch *patches; unsigned count;',
             '    unsigned char psha[32], bsha[32];',
             '};']

    def array(name, raw):
        lines.append('static const unsigned char ' + name + '[] = {')
        lines.extend(', '.join(str(x) for x in raw[i:i + 24]) + ','
                     for i in range(0, len(raw), 24))
        lines.append('};')

    def digest(raw):
        return '{' + ', '.join(str(x) for x in hashlib.sha256(raw).digest()) + '}'

    array('base_primary', p)
    array('base_backup', b)
    records = []
    for index, case in enumerate(cases):
        spans = (*case['archives'], *case['live'])
        patches = [(area, offset, value) for area, (before, after) in enumerate(zip((p, b, p, b), spans))
                   for offset, value in enumerate(after) if value != before[offset]]
        lines.append(f'static const struct repair_patch patch_{index}[] = {{')
        lines.extend('{%d,%d,%d},' % patch for patch in patches)
        if not patches:
            lines.append('{0, 0, 0},')
        lines.append('};')
        records.append('{"%s", %d, %d, patch_%d, %d, %s, %s},' %
                       (case['name'], case['role'], case['accepted'], index, len(patches),
                        digest(spans[0]), digest(spans[1])))
    lines += ['static const struct repair_fixture fixtures[] = {', *records, '};']
    path.write_text('\n'.join(lines) + '\n')
    return {'cases': len(cases), 'case_names': [case['name'] for case in cases],
            'edge_bytes': len(p) + len(b),
            'fixture_source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'pmbr_policy': 'explicit captured saturation; public generator 512-unit convention normalized'}
