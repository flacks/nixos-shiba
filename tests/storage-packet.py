#!/usr/bin/env python3
"""Exercise the frozen read-only packet without a device or network."""

from pathlib import Path
import hashlib
import json
import runpy
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
fixture = runpy.run_path(str(ROOT / 'tests/ufs-host-packet.py'))['fixture']


def main():
    source = ROOT / 'tools/shiba_storage_packet.py'
    assert source.is_file(), 'The one-boot read-only storage packet is missing'
    from shiba_storage_packet import CODE, LIMITS, MODES
    from shiba_ufs_live import private_json
    assert MODES == ('check', 'init', 'enter', 'gate-boot', 'gate', 'return-b', 'final', 'stop')
    assert LIMITS['normal_ram_boots'] == LIMITS['maximum_ram_boots'] == 1
    assert LIMITS['metadata_read_commands'] == 6 and LIMITS['metadata_read_bytes'] == 221184
    for field in ('original_uploads', 'firmware_boot_a_flashes',
                  'filesystem_write_budget_bytes', 'raw_restore_write_commands',
                  'raw_restore_payload_bytes', 'raw_restore_flushes',
                  'read_only_reopen_attempts'):
        assert LIMITS[field] == 0, field
    checks = 0
    for scenario in ('check', 'unapproved', 'wrong-schema', 'write-budget',
                     'extra-mode', 'extra-code', 'modified-code', 'missing-geometry', 'metadata-budget'):
        with tempfile.TemporaryDirectory(prefix='shiba-storage-packet-') as temporary:
            root = Path(temporary)
            plan, unused = fixture(root)
            code = root / 'code'
            code.chmod(0o700)
            for name in CODE:
                target = code / name
                if target.exists():
                    continue
                target.write_bytes((ROOT / 'tools' / name).read_bytes())
                target.chmod(0o400)
                plan['code'][name] = hashlib.sha256(target.read_bytes()).hexdigest()
            plan['schema'] = 'shiba-storage-snapshot-v1'
            plan['limits'] = dict(LIMITS)
            geometry = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
            for name, field in [('storage-inventory.json', 'inventory'),
                                ('storage-assessment.json', 'assessment')]:
                if scenario == 'missing-geometry':
                    continue
                private_json(root / name, geometry[field])
                plan['evidence'][name] = hashlib.sha256((root / name).read_bytes()).hexdigest()
            mode = 'check'
            if scenario == 'unapproved':
                mode = 'init'
            elif scenario == 'wrong-schema':
                plan['schema'] = 'shiba-ufs-persistence-v1'
            elif scenario == 'write-budget':
                plan['limits']['raw_restore_write_commands'] = 1
            elif scenario == 'metadata-budget':
                plan['limits']['metadata_read_bytes'] += 4096
            elif scenario == 'extra-mode':
                mode = 'filesystem-boot'
            elif scenario == 'extra-code':
                (code / 'unreviewed.py').write_bytes(b'')
            elif scenario == 'modified-code':
                target = code / 'shiba_storage_packet.py'
                target.chmod(0o600)
                target.write_bytes(target.read_bytes() + b'\n')
                target.chmod(0o400)
            code.chmod(0o500)
            target = root / 'plan.json'
            target.chmod(0o600)
            target.write_text(json.dumps(plan) + '\n')
            target.chmod(0o400)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            result = subprocess.run(
                ['rtk', 'proxy', sys.executable, '-B', str(code / source.name),
                 str(root), '--plan-sha256', digest, mode],
                capture_output=True, timeout=15)
            assert (result.returncode == 0) == (scenario == 'check'), (scenario, result)
            assert not (root / 'runtime').exists(), scenario
            checks += 1
    print(json.dumps({'controls_passed': checks,
                      'scope': 'Frozen files, CLI, strict one-boot read-only scope; no device'}))


if __name__ == '__main__':
    main()
