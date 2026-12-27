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
  postBuild = ''
    mkdir -p "$out/lib/systemd/system" "$out/libexec"
    cp ${../../tools/shiba-wifi.py} "$out/libexec/shiba-wifi.py"
    cp ${../../tools/shiba-wlan-layout.py} "$out/libexec/shiba-wlan-layout.py"
    {
      echo '#!${python3Minimal}/bin/python3 -IB'
      sed 's|@regdb@|${pkgs.wireless-regdb}|g' ${./boot.py}
    } > "$out/bin/shiba-wifi-boot"
    chmod +x "$out/bin/shiba-wifi-boot"
    sed "s|@out@|$out|g" ${./shiba-wifi-boot.service} > "$out/lib/systemd/system/shiba-wifi-boot.service"
  '';
}
