"""Fastboot identity/argv models with actual public sealed-FD child transfer."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import json
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_fastboot as transport
from shiba_ufs_backup import run
from shiba_ufs_filesystem_host import sealed_asset

SERIAL = 'SHIBAPUBLIC123'
BINDING = hashlib.sha256(SERIAL.encode()).hexdigest()
VERSION = 'ripcurrent-public-fixture'
checks = []
with tempfile.TemporaryDirectory(prefix='shiba-fastboot-', dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    asset = fixture_home/'public-asset'
    payload = b'public inherited-FD fixture\n'*1000
    asset.write_bytes(payload)
    asset.chmod(0o400)
    digest = hashlib.sha256(payload).hexdigest()
    values = {'product':'shiba','current-slot':'b','unlocked':'yes','is-userspace':'no',
              'has-slot:boot':'yes','slot-count':'2','snapshot-update-status':'none',
              'slot-unbootable:b':'no','version-bootloader':VERSION,
              'partition-size:boot_a':'0x04000000','max-download-size':'0x0f000000'}

    class Model:
        def __init__(self, changes=None, listing=None):
            self.values = dict(values, **(changes or {}))
            self.listing = listing or (SERIAL+' fastboot\n0123456789ABCDEF fastboot\n')
            self.commands = []
            self.mutations = []
            self.now = 100.0
            self.mutation_exit = 0
            self.loaded = []
        def __call__(self, argv, timeout, **kwargs):
            self.commands.append(list(argv))
            assert timeout > 0
            if argv == ['fastboot','devices']:
                return subprocess.CompletedProcess(argv,0,self.listing.encode(),b'')
            assert argv[:3] == ['fastboot','-s',SERIAL], 'Probed a different endpoint'
            if argv[3] == 'getvar':
                key = argv[4]
                return subprocess.CompletedProcess(argv,0,b'',(key+': '+self.values[key]+'\nFinished. Total time: 0.001s\n').encode())
            self.mutations.append(list(argv))
            descriptor, = kwargs['pass_fds']
            assert argv[-1] == '/proc/self/fd/'+str(descriptor)
            child = 'import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())'
            response = run([sys.executable,'-c',child,argv[-1]],timeout=5,pass_fds=(descriptor,))
            assert response.returncode == 0 and response.stdout == (digest+'\n').encode(), response
            return subprocess.CompletedProcess(argv,self.mutation_exit,b'',b'fixture firmware result\n')
        @contextmanager
        def public_asset(self, path, size, sha):
            self.loaded.append((str(path),size,sha))
            with sealed_asset(asset,len(payload),digest) as descriptor:
                yield descriptor

    def session(model, **kwargs):
        return transport.FastbootSession.probe(BINDING, VERSION, runner=model,
                                               clock=lambda:model.now, **kwargs)

    def refused(label, model, invoke):
        before = len(model.mutations)
        try:
            invoke()
        except (ValueError,OSError):
            pass
        else:
            raise AssertionError('Accepted invalid transport: '+label)
        assert len(model.mutations) == before, 'Mutated on failed gate: '+label
        checks.append(label)

    model = Model()
    channel = session(model)
    assert channel.endpoint['target_binding'] == BINDING and channel.endpoint['slot'] == 'b'
    assert channel.endpoint['boot_a_bytes'] == 67108864
    for role in ('filesystem','restore'):
        result = channel.ram_boot(role,asset,asset_loader=model.public_asset)
        assert result.returncode == 0
        assert model.mutations[-1][3] == 'boot' and len(model.mutations[-1]) == 5
        spec = transport.IMAGES[role]
        assert model.loaded[-1] == (str(asset),spec['bytes'],spec['sha256'])
        checks.append('exact '+role+' image spec and inherited FD argv')
    channel.restore_original(asset,asset_loader=model.public_asset)
    assert model.mutations[-1][3:5] == ['flash','boot_a'] and len(model.mutations[-1]) == 6
    assert model.loaded[-1] == (str(asset),67108864,transport.ORIGINAL_SHA256)
    checks.append('firmware fallback only addresses full known-original boot_a')
    model.mutation_exit = 1
    before = len(model.mutations)
    assert channel.restore_original(asset,asset_loader=model.public_asset).returncode == 1
    assert len(model.mutations) == before+1
    checks.append('reported firmware failure never retries inside transport')
    refused('unknown RAM role',model,lambda:channel.ram_boot('android',asset,asset_loader=model.public_asset))
    refused('production asset loader refuses public fixture',model,lambda:channel.restore_original(asset))
    model.now += 16
    refused('expired firmware capability proof',model,lambda:channel.ram_boot('restore',asset,asset_loader=model.public_asset))
    for key,value in (('product','instantnoodle'),('current-slot','a'),('unlocked','no'),
                      ('is-userspace','yes'),('has-slot:boot','no'),('slot-count','1'),
                      ('snapshot-update-status','merging'),('slot-unbootable:b','yes'),
                      ('version-bootloader','changed'),('partition-size:boot_a','0x02000000'),
                      ('max-download-size','0x02000000'),('partition-size:boot_a','67108864'),
                      ('unlocked','yes\nunlocked: no'), ('unlocked','yes\n unlocked: no'),
                      ('unlocked','yes\n\tunlocked: no'), ('unlocked','yes\n\x1funlocked: no'),
                      ('unlocked','yes\nunlocked : no'), ('unlocked','yes\nUNLOCKED: no'),
                      ('unlocked','yes\nINFO bounded\x00chatter')):
        model = Model({key:value})
        refused('firmware gate '+key+'='+value,model,lambda:session(model))
    for listing in ('','0123456789ABCDEF fastboot\n',SERIAL+' fastboot\nOTHERPIXEL fastboot\n',
                    'WRONGPIXEL fastboot\n',SERIAL+' fastboot extra\n'):
        model = Model(listing=listing)
        if listing == '': model.listing = ''
        refused('unique exact endpoint '+repr(listing),model,lambda:session(model))
    model = Model()
    channel = session(model)
    model.listing = 'WRONGPIXEL fastboot\n'
    refused('endpoint changed before command',model,lambda:channel.restore_original(asset,asset_loader=model.public_asset))
    model = Model()
    channel = session(model)
    model.values['current-slot'] = 'a'
    refused('firmware slot changed after probe',model,lambda:channel.restore_original(asset,asset_loader=model.public_asset))
    model = Model({'unlocked':'yes\r\nINFO bounded reply'})
    session(model)
    checks.append('normal CRLF INFO and Finished chatter preserved')
    model = Model()
    channel = session(model)
    model.values['unlocked'] = 'yes\n unlocked: no'
    refused('contradictory producer before submission',model,lambda:channel.restore_original(asset,asset_loader=model.public_asset))
print(json.dumps({'controls_passed':len(checks),
                  'scope':'modeled fastboot replies/argv; actual public sealed memfd through RTK child; no device/network/original backup'}))
