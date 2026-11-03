{ config, lib, ... }:
{
  options.mobile.hardware.socs.google-zuma.enable = lib.mkEnableOption "Google Zuma (Tensor G3)";
  config = lib.mkIf config.mobile.hardware.socs.google-zuma.enable {
    mobile.system.system = "aarch64-linux";
  };
}
