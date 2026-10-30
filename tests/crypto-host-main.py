"""Exercise actual host helpers against a disposable UART/command boundary."""
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import base64,contextlib,hashlib,importlib.util,io,json,os,stat,subprocess,sys,tempfile
from types import SimpleNamespace
from unittest.mock import patch
A=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(A/'tools'))
HOST=Path(os.environ.get('SHIBA_WATCHDOG_HOST_SOURCE',str(A/'tools/shiba_watchdog_host.py')))
assert HOST.is_file(), 'watchdog host transport is missing'
sys.path.insert(0,str(HOST.parent))
spec=importlib.util.spec_from_file_location('host',HOST);h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
blob=b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'X'*32
key='ssh-ed25519 '+base64.b64encode(blob).decode()
profile=dict(trial='mainline-ram-crypto-80',release='7.3.0-rc7-shiba-crypto-ram1',variant='mainline-ram-crypto-80',serial='shiba-crypto80',alias='mainline-ram-crypto-80')
def key_for_crypto(raw): return h.uart_host_key(raw,release=profile['release'],trial=profile['trial'],variant=profile['variant'])
banner='Linux version 7.3.0-rc7-shiba-crypto-ram1 (fixture)\n'
variant='SHIBA_MAINLINE_VARIANT variant=mainline-ram-crypto-80\n'
init='SHIBA_MAINLINE_INIT_REACHED trial=mainline-ram-crypto-80 release=7.3.0-rc7-shiba-crypto-ram1\n'
record='SHIBA_DEBUG_SSH_HOST_KEY trial=mainline-ram-crypto-80 key='+key+' root@fixture\n'
assert key_for_crypto((banner+variant+init+record).encode())==key
assert key_for_crypto((banner+variant+init+record+record.rstrip('\n')).encode()) is None
assert key_for_crypto((banner+variant+init+record).replace('\n','\r\n').encode())==key
for raw in [init+record,banner+variant+init+record.rstrip('\n'),banner+variant+init+'Linux version stock\n'+record]:
 assert key_for_crypto(raw.encode()) is None,raw
for raw in [(banner+variant+init+record).replace('trial=mainline-ram-crypto-80','trial=wrong'),banner+variant+init+init+record,banner+variant+init+'garbage'+record,banner+variant+init+record+record,banner+record+init,(banner+variant+init+record).replace('ssh-ed25519 ','ssh-rsa '),(banner+variant+init+record).replace(' root@fixture','\vroot@fixture'),(banner+variant+init+record).replace(key,'ssh-ed25519 !!!!')]:
 try:key_for_crypto(raw.encode())
 except (RuntimeError,ValueError):pass
 else:raise AssertionError('Malformed/ambiguous key accepted')
cases=[]
with tempfile.TemporaryDirectory(prefix='shiba-host-ssh-') as td:
 root=Path(td);device=root/'device';device.mkdir();other_device=root/'other-device';other_device.mkdir()
 for kind in ['success','rename-before-address','rename-after-address','renamed-applied-timeout','different-device','different-ifindex','applied-timeout','ssh-failure','cleanup-failure','expired-command','diagnostics-failure','no-uart-key','observation-failure','observation-rejected','duplicate-attempt','missing-variant','reserved-field']:
  folder=root/kind;folder.mkdir();body=b'fixtureimage';digest=hashlib.sha256(body).hexdigest()
  iface=folder/'net/shiba';iface.mkdir(parents=True);(iface/'device').symlink_to(device);(iface/'ifindex').write_text('42');current=[iface]
  def rename():
   dest=current[0].with_name('renamed');current[0].rename(dest);current[0]=dest
  for name,value in {'manifest.json':dict(candidate_sha256=digest,trial='mainline-ram-crypto-80',kernel_release='7.3.0-rc7-shiba-crypto-ram1',variant='mainline-ram-crypto-80'),'approval.json':dict(approved_by_owner=True,candidate_sha256=digest),'boot-attempt.json':dict(candidate_sha256=digest,host_monotonic=0)}.items():(folder/name).write_text(json.dumps(value))
  if kind=='missing-variant':
   value=json.loads((folder/'manifest.json').read_text());del value['variant'];(folder/'manifest.json').write_text(json.dumps(value))
  (folder/'boot-mainline.img').write_bytes(body)
  (folder/'uart-screen.private.log').write_text(banner+variant+init+(record if kind!='no-uart-key' else ''))
  if kind=='duplicate-attempt':(folder/'host-traffic-attempt.json').write_text('{}')
  clock=[0.];active=[];calls=[];observation_calls=[]
  def sleep(seconds):clock[0]+=seconds
  def run(argv,**kw):
   assert argv[:2]==['rtk','proxy'];args=argv[2:];calls.append(args)
   out='';code=0
   if args[:3]==['ip','-j','address']:
    out=json.dumps([dict(ifindex=42,flags=['UP'],addr_info=[])])
    if kind=='rename-before-address':rename()
    elif kind=='different-device':(iface/'device').unlink();(iface/'device').symlink_to(other_device)
    elif kind=='different-ifindex':(iface/'ifindex').write_text('43')
   elif args[:4]==['sudo','-n','ip','address']:
    assert args[-1]==current[0].name,('stale interface name',kind,args,current[0].name)
    if args[4]=='add':
     active.append('172.16.88.1/30')
     if kind in ('rename-after-address','renamed-applied-timeout'):rename()
     if kind=='renamed-applied-timeout':raise subprocess.TimeoutExpired(argv,kw['timeout'])
     if kind=='applied-timeout':raise subprocess.TimeoutExpired(argv,kw['timeout'])
    elif args[4]=='del':
     if kind=='cleanup-failure':code=1
     else:active.clear()
    else:raise AssertionError(args)
   elif args[0]=='ping':out='3 packets transmitted, 3 received, 0% packet loss'
   elif args[0]=='curl':out='SHIBA_RNDIS_PROOF trial=mainline-ram-crypto-80 release=7.3.0-rc7-shiba-crypto-ram1\n'
   elif args[0]=='ssh':
    assert 'StrictHostKeyChecking=yes' in args and 'ForwardAgent=no' in args and 'ClearAllForwardings=yes' in args
    assert (folder/'ssh-known_hosts').read_text()=='mainline-ram-crypto-80 '+key+'\n'
    if kind=='expired-command':clock[0]+=860
    if kind=='ssh-failure':code=255
    elif '-tt' in args:
     assert stat.S_ISFIFO(os.fstat(kw['stdin']).st_mode);out='SHIBA_PTY_PROOF'
    elif 'SHIBA_SSH_PROOF' in args[-1]:out='SHIBA_SSH_PROOF trial=mainline-ram-crypto-80 release=7.3.0-rc7-shiba-crypto-ram1\n'
    else:
     out='process diagnostics fixture'
     if kind=='diagnostics-failure':code=1
   else:raise AssertionError(args)
   return SimpleNamespace(returncode=code,stdout=out,stderr='')
  def observation(artifacts,make_ssh,still_same,deadline):
   observation_calls.append(artifacts)
   assert active==['172.16.88.1/30'] and still_same() and deadline==850
   assert 'StrictHostKeyChecking=yes' in make_ssh('fixture-command')
   if kind=='observation-failure':raise RuntimeError('fixture observation failure')
   return dict(accepted=kind!='observation-rejected',fixture=True)
  with patch.object(h,'process_run',lambda argv,**kwargs:run(['rtk','proxy',*argv],**kwargs),create=True),patch.object(h,'collect_watchdog',observation,create=True),patch.object(h,'find_interface',lambda **kw:current[0] if kw=={'serial':'shiba-crypto80'} else None),patch.object(h.subprocess,'run',run),patch.object(h.time,'sleep',sleep),patch.object(h.time,'monotonic',lambda:clock[0]),patch.object(sys,'argv',[str(HOST),str(folder)]),contextlib.redirect_stdout(io.StringIO()):
   if kind in ('missing-variant','reserved-field'):
    try:h.main(profile=profile,observer=observation,observation_field='accepted' if kind=='reserved-field' else 'ram_crypto_observation')
    except ValueError:pass
    else:raise AssertionError('Invalid host contract accepted')
    assert not calls and not (folder/'host-traffic-attempt.json').exists()
   elif kind=='duplicate-attempt':
    try:h.main(profile=profile,observer=observation,observation_field='ram_crypto_observation')
    except FileExistsError:pass
    else:raise AssertionError('Duplicate attempt accepted')
    assert not calls
   else:
    code=h.main(profile=profile,observer=observation,observation_field='ram_crypto_observation');result=json.loads((folder/'host-traffic-result.json').read_text())
    success=kind in ('success','rename-before-address','rename-after-address')
    assert (code==0)==success and result['accepted']==success,(kind,result)
    assert not active or kind=='cleanup-failure',kind
    if success:
     assert len([x for x in calls if x[0]=='ssh'])==6
     assert len(observation_calls)==1 and result['ram_crypto_observation']['accepted'],('Backup hook not required for acceptance',kind,result)
    if kind in ('observation-failure','observation-rejected'):assert len(observation_calls)==1
    if kind in ('different-device','different-ifindex'):assert not result['network_writes']
  cases.append(kind)
print(json.dumps({'key_parser_controls':14,'host_main_cases':cases,'host_sha256':hashlib.sha256(HOST.read_bytes()).hexdigest(),'scope':'Actual host main and key parser; UART/USB identity/time/command boundaries modeled, no host or phone mutations'}))
