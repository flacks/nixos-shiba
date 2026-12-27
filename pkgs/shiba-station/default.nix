# SPDX-License-Identifier: GPL-2.0-only
{ pkgs }:
let
  inherit (pkgs) lib wpa_supplicant iw iperf3 iproute2 ethtool busybox python3Minimal;
  path = lib.makeBinPath [ wpa_supplicant iw iperf3 iproute2 ethtool busybox ];
  client = pkgs.writeTextFile {
    name = "shiba-station";
    destination = "/bin/shiba-station";
    executable = true;
    text = "#!${python3Minimal}/bin/python3 -IB\n"
      + builtins.replaceStrings [ "@toolPath@" ] [ path ] (builtins.readFile ./station.py);
  };
in
pkgs.symlinkJoin {
  name = "shiba-station-tools";
  paths = [ client iw iperf3 iproute2 ethtool wpa_supplicant ];
}
