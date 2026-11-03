{ shibaAuthorizedKeys, ... }:
{
  mobile.boot.stage-1 = {
    gui.enable = false;
    luks.passwordInput = "ssh";
    shibaWatchdog.enable = true;
    ramRoot.enable = true;
    compression = "xz";
    xzThreads = 1;
    networking = {
      enable = true;
      interface = "usb0";
      IP = "172.16.88.2";
      hostIP = "172.16.88.1";
      netmask = "255.255.255.252";
      dhcp.enable = false;
    };
    ssh = {
      enable = true;
      authorizedKeys = shibaAuthorizedKeys;
      allowUnauthenticated = false;
      retireWithCgroup = true;
    };
  };
  boot = {
    growPartition = false;
    initrd.luks = {
      cryptoModules = [ ];
      devices.mobile-root = {
        device = "/run/shiba-ram-root/root.luks";
      };
    };
  };
  fileSystems."/" = {
    device = "/dev/mapper/mobile-root";
    fsType = "ext4";
    autoResize = false;
    options = [ "noatime" ];
  };
  swapDevices = [ ];
  zramSwap.enable = false;
  networking = {
    useDHCP = false;
    useNetworkd = true;
    networkmanager.enable = false;
    firewall.interfaces.usb0.allowedTCPPorts = [ 22 ];
  };
  systemd.network = {
    links."10-shiba-usb" = {
      matchConfig = { OriginalName = "usb0"; MACAddress = "02:68:00:00:00:02"; };
      linkConfig = { Name = "usb0"; NamePolicy = ""; MACAddressPolicy = "none"; };
    };
    networks."10-shiba-usb" = {
      matchConfig.Name = "usb0";
      address = [ "172.16.88.2/30" ];
      linkConfig.RequiredForOnline = "no";
      networkConfig = { DHCP = "no"; LinkLocalAddressing = "no"; IPv6AcceptRA = false; };
    };
  };
  services.openssh = {
    enable = true;
    settings = {
      KbdInteractiveAuthentication = false;
      PasswordAuthentication = false;
      PermitRootLogin = "prohibit-password";
    };
  };
  users.users.root.openssh.authorizedKeys.keys = shibaAuthorizedKeys;
  system.nixos-init.enable = false;
  system.stateVersion = "26.05";
}
