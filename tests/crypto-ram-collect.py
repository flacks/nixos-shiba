"""Actual collector with modeled read-only SSH/clock boundaries and real journals."""
from pathlib import Path
import json
import runpy
import subprocess
import tempfile

fixtures=runpy.run_path(str(Path(__file__).with_name('crypto-ram-observe.py')))
h=fixtures['h'];frame=fixtures['frame'];good=fixtures['good'];sample=fixtures['sample']
with tempfile.TemporaryDirectory(prefix='shiba-crypto-collect-') as temporary:
    root=Path(temporary)
    for kind in ['success','pending','unstable','worker-failed','cleanup-lie','never-exits',
                 'gone-no-result','ssh-failed','bad-ufs','no-completion','changed-interface']:
        folder=root/kind;folder.mkdir()
        uart=fixtures['prefix']+fixtures['supervisor']+fixtures['started']
        completion=fixtures['complete']
        if kind=='worker-failed':completion=completion.replace('accepted=true','accepted=false').replace('transaction=0','transaction=1')
        if kind!='no-completion':uart+=completion
        uart+=fixtures['inventory']+fixtures['proof']
        if kind=='bad-ufs':uart=uart.replace(h.BOOT_B_SHA256,'0'*64)
        (folder/'uart-screen.private.log').write_text(uart)
        (folder/'expected-partitions.json').write_text(json.dumps(fixtures['expected']))
        clock=[0.];queries=[];samples=[0]
        def sleep(seconds):clock[0]+=seconds
        def runner(argv,**kwargs):
            command=argv[-1];queries.append(command)
            if kind=='ssh-failed':return subprocess.CompletedProcess(argv,255,'','fixture connection failure')
            if command==fixtures['watchdog'].QUERY:
                raw=fixtures['watchdog_pair'](20000+int(clock[0]*100),40+int(clock[0]//5))
            elif 'worker_pid=42' in command:
                samples[0]+=1
                value=dict(sample)
                if kind=='pending' and samples[0]==1:value.update(result=None,worker_alive=1,loop_bound=1)
                if kind=='unstable' and samples[0]==1:value.update(stable=0,loop_bound=1)
                if kind=='worker-failed':value['result']={**good,'accepted':False,'transaction_exit':1}
                if kind=='cleanup-lie':value['loop_bound']=1
                if kind=='never-exits':value['worker_alive']=1
                if kind=='gone-no-result':value['result']=None
                raw=frame(value)
            elif command=='cat /run/crypto-ram-worker.log':raw='fixture worker log\n'
            else:raise AssertionError(('Unexpected remote command',command))
            return subprocess.CompletedProcess(argv,0,raw,'')
        accepted=kind in ['success','pending','unstable']
        try:
            result=h.collect(folder,lambda command:['ssh',command],lambda:kind!='changed-interface',
                             40,runner=runner,clock=lambda:clock[0],sleeper=sleep)
        except (RuntimeError,ValueError):
            assert not accepted,kind
        else:
            assert accepted and result['accepted'] and result['worker_retired'],(kind,result)
            assert result['watchdog']['feed_increase']>=1 and result['ufs']['partitions']==62
            assert json.loads((folder/'crypto-worker-result.json').read_text())==good
        assert (folder/'crypto-observations.private.jsonl').exists(),kind
        assert clock[0]<40,kind
print('Crypto collector:11 completion/failure/retirement/identity cases passed; no network mutation')
