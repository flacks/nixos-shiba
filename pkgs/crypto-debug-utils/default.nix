{
  callPackage,
  lib,
  stdenv,
  dropbear,
  cryptsetup,
  lvm2,
  e2fsprogs,
  mobileNixosSrc,
  name ? "shiba-crypto-size",
  extraPackages ? [ ],
}:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

let
  mkExtraUtils = callPackage (mobileNixosSrc + "/overlay/lib/extra-utils.nix") { };
in
mkExtraUtils {
  inherit name;
  packages = [
    { package = dropbear; binaries = [ "dropbear" "dropbearkey" ]; }
    { package = cryptsetup; binaries = [ "cryptsetup" ]; }
    { package = lib.getBin lvm2; binaries = [ "dmsetup" ]; }
    {
      package = e2fsprogs;
      binaries = [ "mke2fs" "e2fsck" "debugfs" ];
      extraCommand = ''
        for name in dropbear dropbearkey cryptsetup dmsetup mke2fs e2fsck debugfs; do
          test -x "$out/bin/$name" || exit 1
        done
      '';
    }
  ] ++ extraPackages;
}
