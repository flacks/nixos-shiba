# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the exact key pipe and token commands on a new synthetic file only."""
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]
kernel = Path(sys.argv[1]).resolve()
disk = "synthetic.luks"
phrase = b"test-only"
os.umask(0o077)


def crypt(*args, **kw):
    return subprocess.run(["cryptsetup", *args, disk], check=True, stdout=subprocess.PIPE, **kw).stdout


def metadata():
    return json.loads(crypt("luksDump", "--dump-json-metadata"))


def enroll(data):
    pid, tty = pty.fork()
    if pid == 0:
        os.execl("./client", "./client")
    try:
        output = b""
        while b"passphrase" not in output.lower():
            assert select.select([tty], [], [], 10)[0], output
            output += os.read(tty, 512)
        os.write(tty, data + b"\n")
        return os.waitpid(pid, 0)[1] == 0
    finally:
        os.close(tty)


with tempfile.TemporaryDirectory() as temp:
    os.chdir(temp)
    cc = ["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function"]
    subprocess.run([*cc, "-DFILTER_TEST", "-I", kernel / "drivers/trusty",
                    repo / "tests/shiba-keymint-root.c", "-o", "filter"], check=True)
    subprocess.run(["./filter"], check=True)
    original = (repo / "tools/shiba-keymint-root.c").read_text()
    source = original.replace('#define ROOT_PART "/dev/sda35"', '#define ROOT_PART "synthetic.luks"')
    assert source != original and "/dev/sda35" not in source
    Path("fixture.c").write_text("#define main unused_client\n" + source + """
#undef main
int main(void) {
    byte test[TEXT] = {0, 10, 255, 2};
    alarm(20);
    return !(crypt_action(ADD, test) && crypt_action(CHECK_SLOT, test));
}
""")
    subprocess.run([*cc, "-I", repo / "tools", "fixture.c", "-o", "client"], check=True)
    with open(disk, "xb") as f:
        f.truncate(64 << 20)
    crypt("luksFormat", "--batch-mode", "--type", "luks2", "--key-slot", "0",
          "--pbkdf", "argon2id", "--pbkdf-memory", "32768", "--pbkdf-parallel", "1",
          "--pbkdf-force-iterations", "4", "--key-file", "-", input=phrase)
    before = metadata()
    crypt("luksHeaderBackup", "--header-backup-file", "backup")
    assert json.loads(subprocess.check_output(["cryptsetup", "luksDump",
                                              "--dump-json-metadata", "backup"])) == before
    script = (repo / "tools/shiba-keymint-root.sh").read_text()
    functions = script[script.index("layout() {"):script.index("start_storage() {")]
    assert "/dev/" not in functions.replace("/dev/null", "") and "ROOT_PART" not in functions
    Path("work").mkdir(mode=0o700)
    Path("work/envelope").write_bytes(b"SHIBAR01" + bytes(range(256)))

    def provider(command, success=True):
        setup = 'set -eu\npart=synthetic.luks\nwork=work\nuuid=$(cryptsetup luksUUID "$part")\n'
        result = subprocess.run(["sh", "-c", setup + functions + "\n" + command], timeout=15)
        assert (result.returncode == 0) == success, command

    provider("layout enroll")
    provider("layout open", False)
    assert not enroll(b"wrong") and metadata() == before
    assert enroll(phrase)
    header = metadata()
    assert set(header["keyslots"]) == {"0", "1"} and header["keyslots"]["0"] == before["keyslots"]["0"]
    provider("layout enroll", False)
    provider("install_token")
    provider("layout open; read_token")
    provider("uuid=unrelated; read_token", False)
    provider("install_token", False)
    assert Path("work/readback").read_bytes() == Path("work/envelope").read_bytes()
    token = metadata()["tokens"]["0"]
    assert token["keyslots"] == ["1"] and token["type"] == "shiba-keymint-dev"
    for field, value in (("type", "other"), ("keyslots", ["0"]), ("uuid", "another"),
                         ("extra", 12), ("envelope", "::::")):
        crypt("token", "remove", "--token-id", "0")
        crypt("token", "import", "--token-id", "0", "--json-file", "-",
              input=json.dumps({**token, field: value}).encode())
        provider("read_token", False)
    crypt("open", "--test-passphrase", "--key-slot", "0", "--key-file", "-", input=phrase)
    print("Synthetic LUKS2 enrollment, binary key, token validation and recovery passed")
