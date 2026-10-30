"""Execute the actual POSIX SSH query with explicit fixture path adapters."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import shiba_crypto_ram_host as h

good=dict(trial=h.TRIAL,preparation_exit=0,transaction_exit=0,cleanup_exit=0,after_exit=0,accepted=True)
with tempfile.TemporaryDirectory(prefix='shiba-crypto-query-') as temporary:
    root=Path(temporary)
    cases=['pending','retired','loop-bound','mapper-alias','mapper-sysfs','mount-present',
           'ufs-writable','ufs-missing','namespace-unavailable','both-namespaces-unavailable','namespace-malformed']
    for case in cases:
        folder=root/case;folder.mkdir()
        for path in ['run/shiba-crypto-ram','sys/block','sys/class/block','dev/mapper','proc','bin']:
            (folder/path).mkdir(parents=True,exist_ok=True)
        names=['sda','sdb','sdc','sdd']+['sda'+str(i) for i in range(1,63)]
        for name in names:
            (folder/'sys/class/block'/name).mkdir()
            (folder/'sys/class/block'/name/'ro').write_text('1\n')
        (folder/'mountinfo').write_text('')
        (folder/'bin/uname').write_text('#!/bin/sh\nprintf "%s\\n" '+h.RELEASE+'\n')
        (folder/'bin/uname').chmod(0o755)
        if case=='pending':(folder/'proc/42').mkdir()
        else:(folder/'run/shiba-crypto-ram/result.json').write_text(json.dumps(good)+'\n')
        if case=='loop-bound':
            (folder/'sys/block/loop0/loop').mkdir(parents=True)
            (folder/'sys/block/loop0/loop/backing_file').write_text('fixture\n')
        if case=='mapper-alias':(folder/'dev/mapper/shiba-ram-crypto-80').symlink_to('/absent-fixture')
        if case=='mapper-sysfs':
            (folder/'sys/block/dm-0/dm').mkdir(parents=True)
            (folder/'sys/block/dm-0/dm/name').write_text('shiba-ram-crypto-80\n')
        if case=='mount-present':(folder/'mountinfo').write_text('1 0 0:1 / /run/shiba-crypto-ram/work rw - tmpfs tmpfs rw\n')
        if case=='ufs-writable':(folder/'sys/class/block/sda/ro').write_text('0\n')
        if case=='ufs-missing':
            (folder/'sys/class/block/sda1/ro').unlink();(folder/'sys/class/block/sda1').rmdir()
        query=h.make_query(42)
        for prefix in ['/run/shiba-crypto-ram','/sys/block','/sys/class/block','/dev/mapper']:
            # The mountinfo comparison is a value, not a filesystem access.
            if prefix=='/run/shiba-crypto-ram':
                query=query.replace(prefix+'/result.json',str(folder/(prefix.lstrip('/')+'/result.json')))
            else:query=query.replace(prefix,str(folder/prefix.lstrip('/')))
        query=query.replace('/proc/$worker_pid',str(folder/'proc')+'/$worker_pid')
        query=query.replace('/proc/self/mountinfo',str(folder/'mountinfo'))
        # This unprivileged host cannot inspect PID1's namespace. Bind the
        # comparison to our real parent namespace, or an absent control path.
        parent_pid=-1 if case in ['namespace-unavailable','both-namespaces-unavailable'] else os.getpid()
        query=query.replace('/proc/1/ns/mnt','/proc/'+str(parent_pid)+'/ns/mnt')
        if case=='both-namespaces-unavailable':query=query.replace('/proc/self/ns/mnt','/proc/-1/ns/mnt')
        if case=='namespace-malformed':
            (folder/'bad-ns').symlink_to('not-a-namespace')
            query=query.replace('/proc/'+str(parent_pid)+'/ns/mnt',str(folder/'bad-ns'))
            query=query.replace('/proc/self/ns/mnt',str(folder/'bad-ns'))
        env={**os.environ,'PATH':str(folder/'bin')+':'+os.environ['PATH']}
        response=subprocess.run(['/bin/sh','-c',query],capture_output=True,text=True,env=env,timeout=5)
        bad=case in ['ufs-writable','ufs-missing','namespace-unavailable','both-namespaces-unavailable','namespace-malformed']
        if response.returncode:
            assert bad,(case,response.stderr)
            continue
        if bad:
            try:h.parse_sample(response.stdout,42)
            except ValueError:pass
            else:raise AssertionError(case)
            continue
        sample=h.parse_sample(response.stdout,42)
        assert sample['stable']==1 and sample['mount_ns_match']==1
        assert sample['worker_alive']==int(case=='pending')
        assert sample['loop_bound']==int(case=='loop-bound')
        assert sample['mapper_present']==int(case in ['mapper-alias','mapper-sysfs'])
        assert sample['mount_present']==int(case=='mount-present')
        assert sample['result']==(None if case=='pending' else good)
print('Crypto SSH query:11 real POSIX-shell cases passed with fixture path adapters and real parent mount-namespace readlink; no device access')
