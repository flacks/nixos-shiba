# SPDX-License-Identifier: GPL-2.0-only
''
    # Reuse the tested DHD teardown, including the ARP offload exclusion,
    # without selecting the RAM-only kernel or its suspend prerequisites.
    sed 's/CONFIG_SHIBA_RAM_WLAN_RADIO/CONFIG_SHIBA_WLAN_AWAKE_TEST/g' \
      ${./shiba-ram-radio.patch} | patch -d "$target" -p1 --fuzz=0
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-ram-carrier.patch}
    # Check enabled notifiers and keep the installed station unit inactive.
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-awake.patch}
    # Count streaming DMA and packet ownership only in restart test kernels.
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-packet-drain.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./shiba-pktid.patch}
  ''
