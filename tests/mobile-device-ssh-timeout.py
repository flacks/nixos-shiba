"""Execute the native controller with service effects modeled, never launched."""
from pathlib import Path
import ast
import base64
import contextlib
import hashlib
import io
import json
import os
import subprocess
import tempfile
from unittest.mock import patch


source = Path(__file__).with_name('mobile-device-ssh-native.py')
tree = ast.parse(source.read_text())
remote = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == 'REMOTE' for t in n.targets))
executable = Path(os.path.realpath('/proc/self/exe'))
payload = dict(files={name: dict(path=str(executable), sha256=hashlib.sha256(executable.read_bytes()).hexdigest())
                      for name in ['compiler', 'loader']}, model='# fixture', daemon='# fixture')
program = remote.replace('PAYLOAD', repr(base64.b64encode(json.dumps(payload).encode()).decode()))
real_mkdtemp = tempfile.mkdtemp
real_rmtree = __import__('shutil').rmtree

for stop_succeeds in [True, False]:
    with tempfile.TemporaryDirectory(prefix='shiba-ssh-timeout-control-') as outer:
        root = Path(outer)
        (root / 'bin').mkdir()
        for name in ['mount', 'unshare']:
            (root / 'bin' / name).touch()
        state = dict(live=False, removed_while_live=False, clock=0)

        def mkdtemp(*args, **kwargs):
            state['fixture'] = real_mkdtemp(prefix='fixture-', dir=root)
            return state['fixture']

        def remove(path, *args, **kwargs):
            state['removed_while_live'] |= state['live']
            return real_rmtree(path, *args, **kwargs)

        def clock():
            state['clock'] += 2
            return state['clock']

        def run(argv, **kwargs):
            name = Path(argv[0]).name
            if name == 'systemd-run':
                state['live'] = True
                state['unit'] = argv[argv.index('--unit') + 1] if '--unit' in argv else 'unowned.service'
                raise subprocess.TimeoutExpired(argv, kwargs['timeout'], output='', stderr='modeled client timeout')
            if name == 'systemctl':
                assert argv[-1] == state['unit'], 'Cleanup addressed a different unit'
                if 'stop' in argv:
                    state['live'] = not stop_succeeds
                    return subprocess.CompletedProcess(argv, 0, '', '')
                assert 'show' in argv
                text = 'LoadState=loaded\nActiveState=active\nControlGroup=/fixture/' + state['unit'] + '\n' if state['live'] else 'LoadState=not-found\nActiveState=inactive\nControlGroup=\n'
                return subprocess.CompletedProcess(argv, 0, text, '')
            return subprocess.CompletedProcess(argv, 0, 'PASS modeled native path\n' if kwargs.get('env') else '', '')

        output = io.StringIO()
        with patch('subprocess.run', run), patch('platform.machine', lambda: 'aarch64'), \
                patch('shutil.which', lambda name: str(root / 'bin' / name)), \
                patch('tempfile.mkdtemp', mkdtemp), patch('shutil.rmtree', remove), \
                patch('time.monotonic', clock), patch('time.sleep', lambda seconds: None), \
                contextlib.redirect_stdout(output):
            exec(compile(program, str(source) + '::REMOTE', 'exec'), {})
        result = json.loads(output.getvalue())
        assert not result['accepted']
        assert not state['removed_while_live'], 'Fixture removed while delegated unit was still live'
        if stop_succeeds:
            assert not state['live'] and result['temporary_tree_retired']
            assert not Path(state['fixture']).exists()
        else:
            assert state['live'] and not result['temporary_tree_retired']
            assert Path(state['fixture']).is_dir(), 'Ambiguous retirement discarded its fixture'
        state['live'] = False  # Model only; outer fixture cleanup launches nothing.
    print('PASS timeout ' + ('retires exact unit before fixture cleanup' if stop_succeeds else 'retains fixture when retirement is unconfirmed'))
