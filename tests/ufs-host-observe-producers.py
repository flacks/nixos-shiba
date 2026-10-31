"""Run actual read-only shell producers against explicit private proc/CLI models."""
from pathlib import Path
import base64
import json
import os
import shlex
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import shiba_ufs_observe as observe
from shiba_ufs_backup import run

checks = []
with tempfile.TemporaryDirectory(prefix='shiba-observe-producer-',dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    fake_proc = fixture_home/'proc'
    (fake_proc/'1'/'fd').mkdir(parents=True)
    (fixture_home/'run'/'watchdog').mkdir(parents=True)
    (fake_proc/'uptime').write_text('100.25 99.00\n')
    stat = lambda pid,state: str(pid)+' (fixture) '+state+' '+' '.join(['0']*18+['123']+['0']*30)+'\n'
    (fake_proc/'1'/'stat').write_text(stat(1,'S'))
    (fake_proc/'1'/'comm').write_text('init\n')
    (fake_proc/'1'/'fd'/'3').symlink_to('/dev/watchdog0')  # Only readlink; no device open.
    (fixture_home/'run'/'watchdog'/'status').write_text(
        'owner_pid=1\nowned=1\nfeeding=1\nfeeds=10\nuptime_cs=10020\ndeadline_cs=91000\n'+
        'timeleft_before=55\ntimeleft_after=60\nreason=running\n')
    release = observe.PROFILES['restore']['release']
    (fixture_home/'bin').mkdir()
    for helper in ('restore','receive'):
        (fixture_home/'bin'/('shiba-ufs-image-'+helper)).symlink_to(
            observe.HELPER_DIRECTORY+'/shiba-ufs-image-'+helper)
    cli = fixture_home/'public-cli.py'
    cli.write_text('''import os,sys
from pathlib import Path
operation=sys.argv[1]
if operation=='uname' and sys.argv[2:]==['-r']: print(RELEASE)
elif operation=='cat':
    for name in sys.argv[2:]: sys.stdout.buffer.write(Path(name).read_bytes())
elif operation=='readlink':
    try: print(os.readlink(sys.argv[-1]))
    except OSError: sys.exit(1)
else: raise AssertionError('Unsupported modeled CLI call')
'''.replace('RELEASE',repr(release)))
    def command(query):
        # These explicit adapters model target release/CLI/sysfs; the real
        # producer, shell control flow, framing and private file reads execute.
        adapted = query.replace('/bin/busybox',shlex.quote(sys.executable)+' '+shlex.quote(str(cli)))
        adapted = adapted.replace('readlink -f /bin/','readlink -f '+str(fixture_home/'bin')+'/')
        adapted = adapted.replace('/proc/',str(fake_proc)+'/').replace('/run/',str(fixture_home/'run')+'/')
        response = run(['/bin/sh','-c',adapted],timeout=10)
        assert response.returncode == 0 and not response.stderr,response
        return response.stdout
    blob = b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20'+b'c'*32
    key = 'ssh-ed25519 '+base64.b64encode(blob).decode()
    trial = observe.PROFILES['restore']['trial']
    uart = ('Linux version '+release+' fixture\nSHIBA_MAINLINE_VARIANT variant='+trial+'\n'+
            'SHIBA_MAINLINE_INIT_REACHED trial='+trial+' release='+release+'\n'+
            'SHIBA_DEBUG_SSH_HOST_KEY trial='+trial+' key='+key+'\n').encode()
    result = observe.parse_cohort(command(observe.COHORT_QUERY),uart,'restore','a'*64)
    assert result['cohort']['pid1_start_tick'] == 123 and result['feed_remaining_centiseconds'] == 80975
    checks.append('actual cohort producer and parser agree')
    query = observe.retirement_query(123)
    assert observe.parse_retirement(command(query),123) is True
    checks.append('absent worker and no executable helpers')
    worker = fake_proc/'123'
    worker.mkdir()
    (worker/'stat').write_text(stat(123,'S'))
    (worker/'comm').write_text('shiba-ufs-image\n')
    (worker/'status').write_text('State:\tS (sleeping)\n')
    (worker/'exe').symlink_to(observe.HELPER_DIRECTORY+'/shiba-ufs-image-restore')
    assert observe.parse_retirement(command(query),123) is False
    checks.append('running restore helper is not retired')
    (worker/'stat').write_text(stat(123,'Z'))
    (worker/'status').write_text('State:\tZ (zombie)\n')
    (worker/'exe').unlink()
    assert observe.parse_retirement(command(query),123) is True
    checks.append('completed zombie with no helper executable')
    orphan = fake_proc/'456'
    orphan.mkdir()
    (orphan/'comm').write_text('shiba-ufs-image\n')
    (orphan/'status').write_text('State:\tS (sleeping)\n')
    (orphan/'exe').symlink_to('/nix/store/4w910yckac6bkljcahnnlljbbaiqxi63-extra-utils-shiba-ufs-debug/bin/shiba-ufs-image-receive')
    assert observe.parse_retirement(command(query),123) is False
    checks.append('orphan receiver prevents retirement report')
    (orphan/'exe').unlink()
    assert observe.parse_retirement(command(query),123) is False
    checks.append('unreadable live helper executable is ambiguous')
    (orphan/'status').write_text('State:\tZ (zombie)\n')
    assert observe.parse_retirement(command(query),123) is True
    checks.append('completed helper zombie is allowed')
print(json.dumps({'controls_passed':len(checks),
                  'scope':'actual shell producers/private files/RTK children; target proc, release and CLI modeled; no physical process/device proof'}))
