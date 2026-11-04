{ lib, shibaRootLayoutDigest, ... }:
{
  imports = [ ./headless-ram-root.nix ];
  mobile.boot.stage-1 = {
    ramRoot.enable = lib.mkForce false;
    shibaPhysicalRoot = {
      enable = true;
      layoutDigest = shibaRootLayoutDigest;
    };
  };
  boot.initrd.luks.devices.mobile-root = {
    device = lib.mkForce "/dev/disk/by-partlabel/nixos-root";
    allowDiscards = false;
  };
  # The installed root does not consume /run. Keep room for metadata and logs.
  boot.specialFileSystems."/run".options = lib.mkForce [
    "nosuid" "nodev" "strictatime" "mode=755" "size=256M"
  ];
}
