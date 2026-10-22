"""Compile and exercise the actual kernel write-eligibility predicate on the host."""
import ctypes
import pathlib
import re
import subprocess
import sys
import tempfile

source = pathlib.Path(sys.argv[1]).read_text()
state = re.search(r"struct shiba_wdt_state \{.*?\n\};", source, re.S).group()
predicate = re.search(r"static bool shiba_wdt_can_feed\(.*?\n\}", source, re.S).group()
with tempfile.TemporaryDirectory() as directory:
    path = pathlib.Path(directory)
    (path/'predicate.c').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32;\n'+state+'\n'+predicate+"\nint allowed(struct shiba_wdt_state s, u32 p) { return shiba_wdt_can_feed(s, p); }\n")
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC', str(path/'predicate.c'), '-o', str(path/'predicate.so')], check=True)
    class State(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint32) for name in ['control', 'reload', 'count', 'window']]
    library = ctypes.CDLL(str(path/'predicate.so'))
    library.allowed.argtypes = [State, ctypes.c_uint32]
    library.allowed.restype = ctypes.c_int
    def check(expected, previous=61000, **changes):
        fields = dict(control=0x1af39, reload=0xffaf, count=60000, window=0x8000)
        fields.update(changes)
        assert bool(library.allowed(State(**fields), previous)) == expected, (expected, previous, fields)
    check(True)
    check(True, previous=0x10000, count=0xffaf)
    check(True, previous=2, count=1)
    check(False, count=0)
    check(False, count=0xffb0, previous=0x10000)
    check(False, previous=60000)
    check(False, previous=59999)
    for bit in range(32):
        check(False, control=0x1af39 ^ (1 << bit))
    for reload in [0, 0xffae, 0x10000]:
        check(False, reload=reload)
    for window in [0, 0x7fff, 0x10000]:
        check(False, window=window)
print('45 write-eligibility cases passed against compiled kernel predicate; scheduling/MMIO require kernel and hardware verification.')
