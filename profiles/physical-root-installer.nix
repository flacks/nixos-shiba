{ seedBytes, seedSha256 }:
{ config, lib, pkgs, ... }:

assert builtins.isInt seedBytes && seedBytes > 0 && seedBytes <= 2 * 1024 * 1024 * 1024;
assert seedBytes / 4096 * 4096 == seedBytes;
assert builtins.isString seedSha256 && builtins.match "[0-9a-f]{64}" seedSha256 != null;

let
  policy = config.mobile.boot.stage-1.shibaPhysicalRoot;
  utilLinux = lib.getBin pkgs.util-linux;
  installer = pkgs.writeScript "shiba-root-install" ''
    #!/bin/sh
    set -eu
    export LC_ALL=C
    readonly state=/run/shiba-root-installer
    readonly seed_bytes=${toString seedBytes}
    readonly seed_sha256=${lib.escapeShellArg seedSha256}
    readonly layout_digest=${lib.escapeShellArg (toString policy.layoutDigest)}
    readonly target=/dev/sda35
    readonly root_bytes=211344666624
    readonly map_name=shiba-root-install
    readonly probe_command=shiba-blkid

    ${builtins.readFile ../tools/shiba-physical-root-install.sh}

    physical_root_install "$@"
  '';
in
{
  assertions = [{
    assertion = policy.enable && policy.layoutDigest != null;
    message = "The Shiba installer requires the bound physical-root profile.";
  }];

  # The temporary installer stages the whole seed before opening the partition.
  boot.specialFileSystems."/run".options = lib.mkOverride 40 [
    "nosuid" "nodev" "strictatime" "mode=755" "size=3G"
  ];
  mobile.boot.stage-1 = {
    contents = [{ object = installer; symlink = "/bin/shiba-root-install"; }];
    extraUtils = lib.mkAfter [{
      package = utilLinux;
      binaries = [ ];
      extraCommand = ''
        install -m0755 ${utilLinux}/bin/blkid "$out/bin/shiba-blkid"
      '';
    }];
  };
}
