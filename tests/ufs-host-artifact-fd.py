"""Actual RTK child file arguments retain sealed bytes across path replacement."""
from pathlib import Path
import fcntl
import hashlib
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_filesystem_host as host
from shiba_ufs_backup import run

checks = []
consumer = '''import hashlib,json,os,sys
with open(sys.argv[1], 'rb') as source:
    data=source.read()
print(json.dumps({'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}))
'''
with tempfile.TemporaryDirectory(prefix='shiba-artifact-fd-', dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    asset = fixture_home / 'public-image'
    payload = b'public image fixture\n' * 1000
    expected = hashlib.sha256(payload).hexdigest()
    asset.write_bytes(payload)
    asset.chmod(0o400)
    with asset.open('rb') as stream:
        response = run([sys.executable, '-c', consumer, '/proc/self/fd/' + str(stream.fileno())],
                       timeout=5, pass_fds=(stream.fileno(),))
    assert response.returncode == 0 and not response.stderr, response
    assert json.loads(response.stdout) == {'sha256': expected, 'bytes': len(payload)}
    checks.append('actual RTK child inherits only explicitly supplied file argument')
    before = set(os.listdir('/proc/self/fd'))
    with host.sealed_asset(asset, len(payload), expected) as descriptor:
        seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
        assert fcntl.fcntl(descriptor, fcntl.F_GET_SEALS) & seals == seals
        asset.unlink()
        asset.write_bytes(b'replaced path')
        asset.chmod(0o400)
        response = run([sys.executable, '-c', consumer, '/proc/self/fd/' + str(descriptor)],
                       timeout=5, pass_fds=(descriptor,))
        assert response.returncode == 0 and not response.stderr, response
        assert json.loads(response.stdout) == {'sha256': expected, 'bytes': len(payload)}
        checks.append('child reads exact sealed original after path replacement')
        response = run([sys.executable, '-c', consumer, '/proc/self/fd/' + str(descriptor)], timeout=5)
        assert response.returncode != 0
        checks.append('descriptor not inherited by default')
    assert set(os.listdir('/proc/self/fd')) == before
    checks.append('all parent descriptors closed')
    for size, sha in ((len(payload), expected), (True, expected), (67108865, expected), (13, 'A' * 64)):
        try:
            with host.sealed_asset(asset, size, sha):
                raise AssertionError('Accepted changed or invalid asset')
        except ValueError:
            pass
        checks.append('changed/invalid asset refused: ' + repr((size, sha)))
    assert set(os.listdir('/proc/self/fd')) == before
print(json.dumps({'controls_passed': len(checks),
                  'scope': 'real private RAM files/sealed memfd/RTK child file argument; no backup/network/device'}))
