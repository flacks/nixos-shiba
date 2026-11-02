"""Bounded fastboot primitives; invoke only through an approved frozen workflow.

Importing this module performs no command. These adapters do not provide phase
authorization, one-use accounting, physical retirement evidence or readback.
The workflow must persist intent before calling a data-transfer method.
"""
import hashlib
import re
import time

from shiba_ufs_backup import run
from shiba_ufs_filesystem_host import ORIGINAL_BYTES, ORIGINAL_SHA256, _require, _sha, sealed_asset

IMAGES = {
    'filesystem': {'bytes':14348288,
        'sha256':'bd6011832d1ee5a577003658e19ef60000e218f548986ce1ef4c851f9a23f5dc'},
    'restore': {'bytes':14348288,
        'sha256':'885a725921bab7686c86608812cb9795bd890fd29a43f176f1bb746a02444f3d'},
}


def _output(response):
    _require(type(response.returncode) is int and response.returncode == 0, 'Fastboot query failed')
    _require(type(response.stdout) is bytes and type(response.stderr) is bytes and
             len(response.stdout) + len(response.stderr) <= 65536, 'Unexpected query response')
    text = (response.stdout + response.stderr).decode('ascii')
    _require(all(character in '\t\r\n' or 32 <= ord(character) <= 126 for character in text) and
             '\r' not in text.replace('\r\n',''), 'Control bytes or malformed query framing')
    return text


def unique_fastboot(binding, runner=run, *, allow_absent=False):
    _require(_sha(binding), 'Invalid endpoint binding')
    _require(type(allow_absent) is bool, 'Invalid absence policy')
    text = _output(runner(['fastboot','devices'], timeout=10))
    candidates = []
    for line in text.splitlines():
        fields = line.split()
        if not fields or fields[0].startswith('01234'):
            continue
        _require(len(fields) == 2 and fields[1] == 'fastboot' and
                 re.fullmatch(r'[A-Za-z0-9]{6,64}',fields[0]), 'Unexpected fastboot enumeration')
        candidates.append(fields[0])
    if not candidates and allow_absent:
        return None
    _require(len(candidates) == 1, 'Need one non-01234 fastboot endpoint')
    serial = candidates[0]
    _require(hashlib.sha256(serial.encode('ascii')).hexdigest() == binding, 'Different fastboot endpoint')
    return serial


def _variable(serial, key, runner):
    text = _output(runner(['fastboot','-s',serial,'getvar',key], timeout=10))
    values = re.findall(r'^(?:\(bootloader\)[ \t]+)?'+re.escape(key)+r':[ \t]*([^\r\n]+?)[ \t]*\r?$', text, re.M)
    # Count malformed/indented/case-altered producers as well as canonical rows.
    # A positive row cannot hide a contradictory producer in ignored chatter.
    producers = re.findall(r'(?<![A-Za-z0-9_-])'+re.escape(key)+r'[ \t]*:', text, re.I)
    _require(len(values) == 1 and len(producers) == 1, 'Missing or ambiguous bootloader variable: '+key)
    return values[0]


def _hex_size(value):
    # Require an explicit radix rather than interpreting ambiguous digits.
    _require(re.fullmatch(r'0x[0-9a-fA-F]{1,8}', value), 'Unrecognized firmware size encoding')
    return int(value,16)


class FastbootSession:
    def __init__(self, binding, serial, endpoint, expected, observed, runner, clock):
        self.binding = binding
        self.serial = serial
        self.endpoint = endpoint
        self.expected = dict(expected)
        self.observed = observed
        self.runner = runner
        self.clock = clock

    @classmethod
    def probe(cls, binding, bootloader_version, *, runner=run, clock=time.monotonic):
        _require(type(bootloader_version) is str and
                 re.fullmatch(r'[A-Za-z0-9_.+-]{1,96}',bootloader_version), 'Invalid bootloader cohort')
        serial = unique_fastboot(binding,runner)
        expected = {'product':'shiba','current-slot':'b','unlocked':'yes','is-userspace':'no',
                    'has-slot:boot':'yes','slot-count':'2','snapshot-update-status':'none',
                    'slot-unbootable:b':'no','version-bootloader':bootloader_version}
        for key,value in expected.items():
            _require(_variable(serial,key,runner) == value, 'Bootloader gate failed: '+key)
        size = _hex_size(_variable(serial,'partition-size:boot_a',runner))
        ceiling = _hex_size(_variable(serial,'max-download-size',runner))
        _require(size == ORIGINAL_BYTES and ceiling >= ORIGINAL_BYTES, 'Firmware extent/download limit changed')
        _require(unique_fastboot(binding,runner) == serial, 'Endpoint changed during probe')
        endpoint = {'target_binding':binding,'product':'shiba','unlocked':True,'slot':'b',
                    'userspace':False,'boot_a_bytes':size,'download_bytes':ceiling}
        return cls(binding,serial,endpoint,expected,clock(),runner,clock)

    def _fresh(self, *, full=False):
        _require(0 <= self.clock() - self.observed <= 15, 'Bootloader capability proof expired')
        _require(unique_fastboot(self.binding,self.runner) == self.serial, 'Endpoint changed before submission')
        if full:
            for key,value in self.expected.items():
                _require(_variable(self.serial,key,self.runner) == value, 'Firmware state changed before submission: '+key)
            for key,field in (('partition-size:boot_a','boot_a_bytes'),('max-download-size','download_bytes')):
                _require(_hex_size(_variable(self.serial,key,self.runner)) == self.endpoint[field],
                         'Firmware extent/download limit changed before submission')
            _require(0 <= self.clock() - self.observed <= 15, 'Capability recheck exceeded freshness limit')

    def _send(self, arguments, path, size, digest, timeout, asset_loader):
        self._fresh()
        with asset_loader(path,size,digest) as descriptor:
            self._fresh(full=True)
            # RTK and the actual command inherit this sole explicit file FD;
            # the pathname can no longer redirect the already-sealed bytes.
            return self.runner(['fastboot','-s',self.serial,*arguments,
                                '/proc/self/fd/'+str(descriptor)],
                               timeout=timeout,pass_fds=(descriptor,))

    def ram_boot(self, role, image, *, asset_loader=sealed_asset):
        _require(type(role) is str and role in IMAGES, 'Unknown RAM image role')
        spec = IMAGES[role]
        return self._send(['boot'],image,spec['bytes'],spec['sha256'],30,asset_loader)

    def restore_original(self, original, *, asset_loader=sealed_asset):
        # Fixed explicit physical partition; no slot-changing, footer/verity,
        # erase/format, sparse, flashall or automatic retry options.
        return self._send(['flash','boot_a'],original,ORIGINAL_BYTES,ORIGINAL_SHA256,120,asset_loader)
