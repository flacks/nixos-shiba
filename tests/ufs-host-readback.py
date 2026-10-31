"""Actual direct file reads into private RAM; target identity/preflight modeled."""
from pathlib import Path
import hashlib
import json
import os
import shlex
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shiba_ufs_backup import run
source = (Path(__file__).resolve().parents[1]/'tools'/'ufs-host-readback.sh').read_text()
from shiba_ufs_readback import parse_readback
checks = []
with tempfile.TemporaryDirectory(prefix='shiba-readback-',dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    original = fixture_home/'public-original'
    chunk = bytes(range(256))*256
    with original.open('xb') as stream:
        for unused in range(1024): stream.write(chunk)
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    programs = {name:shutil.which(name) for name in ('dd','stat','mkdir','chmod','sha256sum','grep','cat')}
    assert all(programs.values())
    for name,mode,change,expected_reads,success in (
        ('gate','gate','none',1,True),('after','after','none',1,True),
        ('wrong-release','gate','release',0,False),('receiver-used','gate','used',0,False),
        ('before-refused','gate','preflight-before',0,False),
        ('conditional-refused','gate','conditional-preflight',0,False),
        ('after-refused','gate','preflight-after',1,False),
        ('bad-mode','other','none',0,False),('short-read','gate','short',1,False),
    ):
        case = fixture_home/name
        case.mkdir()
        (case/'run'/'ufs-image-restore').mkdir(parents=True)
        restore = case/'run'/'ufs-image-restore'
        if mode == 'after':
            for lease in ('receive-once','transport-once'):
                (restore/lease).touch()
                (restore/lease).chmod(0o600)
            (restore/'ready').write_bytes(b'SHIBA_UFS_IMAGE_RECEIVED_V1\n')
            (restore/'ready').chmod(0o400)
            shutil.copyfile(original,restore/'boot-a.original')
            (restore/'boot-a.original').chmod(0o400)
        if change == 'used': (restore/'receive-once').touch()
        device = original
        if change == 'short':
            device=case/'public-short'
            with device.open('xb') as stream: stream.truncate(67104768)
        cli = case/'cli.py'
        cli.write_text('''import json,os,subprocess,sys
from pathlib import Path
root=Path(ROOT); operation=sys.argv[1]; args=sys.argv[2:]
with (root/'operations.jsonl').open('a') as stream: stream.write(json.dumps([operation,*args])+'\\n')
if operation=='id' and args==['-u']: print('0')
elif operation=='uname' and args==['-r']: print(RELEASE)
elif operation=='stat' and '-f' in args: print('1021994')
elif operation=='stat' and '%u:%a:%h:%s' in args:
    value=subprocess.check_output([PROGRAMS[operation],*args],text=True).strip().split(':');value[0]='0';print(':'.join(value))
else: sys.exit(subprocess.run([PROGRAMS[operation],*args]).returncode)
'''.replace('ROOT',repr(str(case))).replace('RELEASE',repr('wrong' if change=='release' else '7.3.0-rc7-shiba-ufs-restore1')).replace('PROGRAMS',repr(programs)))
        preflight = case/'preflight.py'
        preflight.write_text('''from pathlib import Path
import sys
counter=Path(COUNTER)
count=int(counter.read_text())+1 if counter.exists() else 1
counter.write_text(str(count))
if CHANGE in ('preflight-before','conditional-preflight') or (CHANGE=='preflight-after' and count==2): sys.exit(1)
print('{"kind":"preflight","accepted":true}')
'''.replace('COUNTER',repr(str(case/'preflight-count'))).replace('CHANGE',repr(change)))
        adapted = source.replace('/bin/busybox',shlex.quote(sys.executable)+' '+shlex.quote(str(cli)))
        adapted = adapted.replace('/run/',str(case/'run')+'/').replace('/dev/sda13',str(device))
        adapted = adapted.replace('/bin/sh /libexec/ufs-image-restore-preflight.sh',
            shlex.quote(sys.executable)+' '+shlex.quote(str(preflight)))
        invocation='ufs_host_readback '+shlex.quote(mode)
        if change=='conditional-preflight': invocation='if '+invocation+'; then exit 0; else exit 1; fi'
        response = run(['/bin/sh','-c',adapted+'\n'+invocation],timeout=15)
        assert (response.returncode==0)==success,(name,response)
        operations=[json.loads(line) for line in (case/'operations.jsonl').read_text().splitlines()] if (case/'operations.jsonl').exists() else []
        reads=[row for row in operations if row[0]=='dd']
        assert len(reads)==expected_reads,(name,reads)
        for row in reads:
            assert row[1:]==['if='+str(device),'of='+str(case/'run'/'shiba-ufs-host-readback'/'image'),
                            'bs=4096','count=16384','iflag=direct']
        if success:
            assert not response.stderr,(name,response.stderr)
            assert parse_readback(response.stdout,receiver_unused=mode=='gate')=={
                'original_sha256':digest,'bytes':67108864,'read_only':True,'receiver_unused':mode=='gate'}
            checks.append(name+' exact64MiB direct read and SHA frame')
            repeated=run(['/bin/sh','-c',adapted+'\nif ufs_host_readback '+shlex.quote(mode)+'; then exit 0; else exit 1; fi'],timeout=5)
            assert repeated.returncode!=0
            operations2=[json.loads(line) for line in (case/'operations.jsonl').read_text().splitlines()]
            assert len([row for row in operations2 if row[0]=='dd'])==expected_reads
            checks.append(name+' RAM-directory lease prevents repeated read')
        else:
            assert not response.stdout
            checks.append(name+' refuses without accepted frame')
    value={'original_sha256':digest,'bytes':67108864,'read_only':True,'receiver_unused':True}
    for field,bad in (('original_sha256','A'*64),('bytes',True),('bytes',67108863),
                      ('read_only',1),('read_only',False),('receiver_unused',1),('receiver_unused',False),('extra',True)):
        frame=(json.dumps(dict(value,**{field:bad}))+'\n').encode()
        try: parse_readback(frame,receiver_unused=True)
        except ValueError: checks.append('readback frame refuses '+field+'='+repr(bad))
        else: raise AssertionError('Accepted invalid readback field')
print(json.dumps({'controls_passed':len(checks),
                  'scope':'actual source shell/direct regular-file reads/RAM output/hash; UID/release/RAM type/device geometry preflight modeled, no block device'}))
