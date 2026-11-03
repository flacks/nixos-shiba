{ shibaDtb, shibaKernel, ... }:
{
  imports = [ ./hardware-zuma.nix ../../pkgs/kernel-mobile/nixos.nix ];

  networking.hostName = "shiba";
  mobile.device = {
    name = "google-shiba";
    identity = { manufacturer = "Google"; name = "Pixel 8"; };
    supportLevel = "best-effort";
  };
  mobile.hardware = {
    soc = "google-zuma";
    ram = 8192;
    screen = { width = 1080; height = 2400; };
  };
  mobile.boot = {
    enableDefaultSerial = true;
    serialConsole = "ttySAC0,115200n8";
    stage-1.kernel = {
      package = shibaKernel;
      modular = false;
      preserveNixOSRequirements = true;
      useNixOSKernel = false;
    };
  };
  # Preserve the resources still owned by the bootloader/firmware handoff.
  boot.kernelParams = [
    "bootloader.pixel.MTE_FORCE_ON"
    "earlycon=exynos4210,mmio32,0x10870000"
    "keep_bootcon"
    "clk_ignore_unused"
    "pd_ignore_unused"
    "regulator_ignore_unused"
    "rdinit=/init"
    "panic=0"
  ];
  mobile.usb = {
    mode = "gadgetfs";
    idVendor = "1d6b";
    idProduct = "0104";
    serialNumber = "shiba-mobile";
    gadgetfs = {
      controller = "11210000.usb";
      functions.rndis = "rndis.usb0";
      maxPower = 100;
      descriptors = {
        bDeviceClass = "0xef";
        bDeviceSubClass = "0x02";
        bDeviceProtocol = "0x01";
        bcdDevice = "0x0100";
        bcdUSB = "0x0200";
      };
      rndis = {
        hostAddress = "02:68:00:00:00:01";
        deviceAddress = "02:68:00:00:00:02";
      };
    };
  };
  # These are the unpacked parameters of the qualified temporary boot image.
  # Generic Android flashing outputs are not the deployment path for this port.
  mobile.system = {
    type = "android";
    android = {
      ab_partitions = true;
      boot_as_recovery = false;
      has_recovery_partition = false;
      device_name = "shiba";
      bootimg = {
        header_version = "2";
        dtb = shibaDtb;
        dtb_offset = "0x11f00000";
        flash = {
          offset_base = "0x00000000";
          offset_kernel = "0x10008000";
          offset_ramdisk = "0x11000000";
          offset_second = "0x00000000";
          offset_tags = "0x10000100";
          pagesize = "4096";
        };
      };
    };
  };
}
