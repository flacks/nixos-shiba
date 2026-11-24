{ lib, shibaRootLayoutDigest, ... }:
{
  imports = [ ./headless-ram-root.nix ../modules/shiba-display-console.nix ];
  mobile.boot.stage-1 = {
    # The console kernel reserves ABL's splash buffer and unmasks DECON0's
    # inherited trigger; the two bounded markers prove the panel refreshes
    # before the LUKS prompt. UART logging is unaffected.
    shibaDisplayConsole.enable = true;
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
