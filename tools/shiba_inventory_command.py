"""Build a bounded, byte-preserving SSH inventory command.

This host-only codec does not connect to a target or admit an inventory phase.
The caller retains the existing source, identity, transport and result gates.
"""
import base64
import gzip
import hashlib
import shlex


MAX_SOURCE_BYTES = 65536
MAX_COMMAND_BYTES = 8192


def build_inventory_command(source: bytes, *, busybox: str = "/bin/busybox") -> str:
    """Verify the exact decoded bytes before one closed-stdin shell execution."""
    if type(source) is not bytes or not 0 < len(source) <= MAX_SOURCE_BYTES or b"\0" in source:
        raise ValueError("Inventory source must be 1..65536 immutable bytes without NUL")
    if (not isinstance(busybox, str) or not busybox.startswith("/") or
            len(busybox) > 4096 or any(value in busybox for value in "\0\r\n")):
        raise ValueError("BusyBox must be one absolute path without NUL or line endings")
    encoded = base64.b64encode(gzip.compress(source, compresslevel=9, mtime=0)).decode("ascii")
    digest = hashlib.sha256(source).hexdigest()
    quoted = shlex.quote(busybox)
    # The sentinel prevents command substitution from stripping source newlines.
    # Explicit status checks are essential: a later successful printf must not
    # hide a failed base64/gzip producer or a failed checksum command.
    wrapper = f"""set -eu
set -o pipefail
shiba_bb={quoted}
shiba_body=$(
    "$shiba_bb" printf %s {shlex.quote(encoded)} |
    "$shiba_bb" base64 -d |
    "$shiba_bb" gzip -dc || exit 1
    "$shiba_bb" printf .
) || exit 1
shiba_body=${{shiba_body%.}}
shiba_hash=$("$shiba_bb" printf %s "$shiba_body" | "$shiba_bb" sha256sum) || exit 1
[ "$shiba_hash" = '{digest}  -' ] || exit 1
exec "$shiba_bb" sh -c "$shiba_body" </dev/null
"""
    command = f"{quoted} timeout -s KILL 30 {quoted} sh -c {shlex.quote(wrapper)}"
    if len(command.encode("utf-8")) > MAX_COMMAND_BYTES:
        raise ValueError("Encoded SSH command exceeds 8192 bytes")
    return command
