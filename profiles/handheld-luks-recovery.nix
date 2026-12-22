# Mobile consumes this field, but this nixpkgs LUKS submodule lacks it.
{ lib, ... }: {
  options.boot.initrd.luks.devices = lib.mkOption {
    type = lib.types.attrsOf (lib.types.submodule {
      options.fallbackToPassword = lib.mkEnableOption "Mobile LUKS recovery after provider failure";
    });
  };
}
