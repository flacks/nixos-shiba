"""A valid frame cannot hide pre-init lifecycle or malformed producer records."""
from pathlib import Path
import runpy

f=runpy.run_path(str(Path(__file__).with_name('crypto-ram-observe.py')))
h=f['h'];prefix=f['prefix'];inventory=f['inventory'];proof=f['proof']
banner,rest=prefix.split('\n',1)
failures=[]
for name in ['supervisor','started','complete']:
    # Keep the overall lifecycle complete; move only this producer before init.
    moved=f[name]
    suffix=''.join(f[n] for n in ['supervisor','started','complete'] if n!=name)
    raw=(banner+'\n'+moved+rest+suffix).encode()
    try:h.worker_events(raw)
    except ValueError:pass
    else:failures.append('pre-init-'+name)
for stem in ['SHIBA_UFS_INVENTORY_BEGIN','SHIBA_UFS_INVENTORY_END','SHIBA_UFS_BLOCK','SHIBA_UFS_READ_PROOF']:
    for delimiter in [':','=']:
        raw=(prefix+inventory+proof+stem+delimiter+' malformed\n').encode()
        try:h.ufs_proof(raw,f['expected'])
        except ValueError:pass
        else:failures.append(stem+delimiter)
for name,raw in [
    ('complete-ufs-before-init',banner+'\n'+inventory+proof+rest),
    ('ufs-begin-before-init',banner+'\n'+inventory.split('\n',1)[0]+'\n'+rest+inventory.split('\n',1)[1]+proof),
]:
    try:h.ufs_proof(raw.encode(),f['expected'])
    except ValueError:pass
    else:failures.append(name)
assert not failures,failures
print('Crypto framing:13 pre-init/malformed-producer controls passed')
