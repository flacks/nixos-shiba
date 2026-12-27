{ lib, pkgs, shibaAuthorizedKeys, ... }:
{
  mobile.boot.stage-1 = {
    gui.enable = false;
    luks.passwordInput = "ssh";
    shibaWatchdog.enable = true;
    ramRoot = {
      enable = true;
      maximumBytes = 2 * 1024 * 1024 * 1024;
    };
    compression = "xz";
    xzThreads = 1;
    earlyInitScripts = lib.mkAfter (builtins.readFile ./shiba-init-stdio.sh);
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
    kernelParams = [ "printk.devkmsg=on" ];
    growPartition = false;
    # The measured full root plus LUKS metadata exceeds the old 25% quota.
    # This is a cap, not reserved memory; leave space above the payload for
    # runtime state and volatile journals on this RAM-backed system.
    specialFileSystems."/run".options = lib.mkForce [
      "nosuid" "nodev" "strictatime" "mode=755" "size=3G"
    ];
    initrd.luks = {
      cryptoModules = [ ];
      devices.mobile-root = {
        device = "/run/shiba-ram-root/root.luks";
      };
    };
  };
  # Keep the complete generated closure and add initial writable headroom.
  # Match the priority of Mobile's complete rootfs definition, then override
  # only its nested padding. A normal-priority parent drops those defaults.
  mobile.generatedFilesystems.rootfs = lib.mkDefault {
    extraPadding = lib.mkForce (256 * 1024 * 1024);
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
      networkConfig = {
        DHCP = "no";
        LinkLocalAddressing = "no";
        IPv6AcceptRA = false;
        # This fixed USB management link needs no discovery. LLDP reception
        # defaults on in networkd and requires AF_PACKET, absent in this kernel.
        LLDP = false;
        EmitLLDP = false;
      };
    };
  };
  services.openssh = {
    # The firewall opens SSH on the USB management link only.
    openFirewall = false;
    enable = true;
    settings = {
      KbdInteractiveAuthentication = false;
      PasswordAuthentication = false;
      PermitRootLogin = "prohibit-password";
    };
  };
  # Publish the identity of this RAM boot through the trusted serial channel.
  # Derive it from sshd's actual key, rather than trusting a stale .pub file.
  systemd.services.sshd.preStart = lib.mkAfter ''
    public_key="$(${pkgs.openssh}/bin/ssh-keygen -y -P "" -f /etc/ssh/ssh_host_ed25519_key)"
    case "$public_key" in
      "ssh-ed25519 "*) ;;
      *) exit 1 ;;
    esac
    printf 'SHIBA_STAGE2_SSH_HOST_KEY %s\n' "$public_key" > /dev/kmsg
  '';
  users.users.root.openssh.authorizedKeys.keys = shibaAuthorizedKeys;
  system.nixos-init.enable = false;
  system.stateVersion = "26.05";
}
