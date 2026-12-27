# SPDX-License-Identifier: GPL-2.0-only
"""Generate a single-use session for the isolated US RAM station test."""

import argparse
import os
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
radio = runpy.run_path(str(HERE / "shiba_ram_radio.py"))
MAGIC = b"shiba-ram-station-v1\0"


def create(path):
    radio["check_destination"](path)
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o400)
        stream.write(MAGIC + os.urandom(40))


def session(path):
    radio["check_private_path"](path)
    radio["wifi"]["private"](path, 0o400)
    data = path.read_bytes()
    if len(data) != len(MAGIC) + 40 or not data.startswith(MAGIC):
        raise ValueError("Expected a disposable RAM station session")
    return "shiba-" + data[-40:-32].hex(), data[-32:].hex()


def client(path):
    ssid, key = session(path)
    return (f'ctrl_interface=/run/wpa\np2p_disabled=1\nnetwork={{\n'
            f'    ssid="{ssid}"\n    psk={key}\n'
            '    key_mgmt=WPA-PSK\n    proto=RSN\n    pairwise=CCMP\n    group=CCMP\n'
            '    scan_freq=2437\n    freq_list=2437\n}\n').encode()


def access_point(path, output):
    ssid, key = session(path)
    radio["check_destination"](output)
    with output.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o400)
        stream.write((f'driver=nl80211\nssid={ssid}\nhw_mode=g\nchannel=6\n'
                      'ap_isolate=1\nmax_num_sta=1\nwpa=2\nwpa_key_mgmt=WPA-PSK\n'
                      f'rsn_pairwise=CCMP\nwpa_psk={key}\n').encode())


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--ap-config", type=Path)
    args = parser.parse_args()
    if args.ap_config:
        access_point(args.session, args.ap_config)
    else:
        create(args.session)
