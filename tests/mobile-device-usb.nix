{ nixpkgs, mobileSource }:
let
  lib = (import nixpkgs { system = "x86_64-linux"; }).lib;
  option = type: default: lib.mkOption { inherit type default; };
  boundary.options = {
    assertions = option (lib.types.listOf lib.types.anything) [ ];
    boot.specialFileSystems = option (lib.types.attrsOf lib.types.anything) { };
    mobile.boot.stage-1 = {
      networking.enable = option lib.types.bool true;
      kernel.modules = option (lib.types.listOf lib.types.str) [ ];
      tasks = option (lib.types.listOf lib.types.path) [ ];
      bootConfig = option (lib.types.attrsOf lib.types.anything) { };
    };
  };
  base.mobile.usb = {
    mode = "gadgetfs";
    idVendor = "1d6b";
    idProduct = "0104";
    gadgetfs.functions.rndis = "rndis.usb0";
  };
  evaluate = values: lib.evalModules {
    modules = [ boundary (mobileSource + "/modules/initrd-usb.nix") { config = base; } { config = values; } ];
  };
  legacy = evaluate { };
  hasOptions = legacy.options.mobile.usb ? serialNumber &&
    legacy.options.mobile.usb.gadgetfs ? controller &&
    legacy.options.mobile.usb.gadgetfs ? descriptors &&
    legacy.options.mobile.usb.gadgetfs ? rndis;
  selected.mobile.usb = {
    serialNumber = "shiba-mobile";
    gadgetfs = {
      controller = "11210000.usb";
      descriptors = {
        bDeviceClass = "0xef";
        bDeviceSubClass = "0x02";
        bDeviceProtocol = "0x01";
        bcdUSB = "0x0200";
        bcdDevice = "0x0100";
      };
      rndis = {
        hostAddress = "02:68:00:00:00:01";
        deviceAddress = "02:68:00:00:00:02";
      };
    };
  };
  summarize = result: {
    bootConfig = result.config.mobile.boot.stage-1.bootConfig;
    failures = map (entry: entry.message) (lib.filter (entry: !entry.assertion) result.config.assertions);
  };
  accepts = values: (builtins.tryEval (builtins.deepSeq (summarize (evaluate values)) true)).success;
in {
  inherit hasOptions;
  legacy = summarize legacy;
} // lib.optionalAttrs hasOptions {
  valid = summarize (evaluate selected);
  halfPair = summarize (evaluate (lib.recursiveUpdate selected { mobile.usb.gadgetfs.rndis.deviceAddress = null; }));
  equalPair = summarize (evaluate (lib.recursiveUpdate selected { mobile.usb.gadgetfs.rndis.deviceAddress = "02:68:00:00:00:01"; }));
  wrongFunction = summarize (evaluate (lib.recursiveUpdate selected {
    mobile.usb.gadgetfs.functions = lib.mkForce { rndis = "gsi.rndis"; };
  }));
  invalidControllerAccepted = accepts (lib.recursiveUpdate selected { mobile.usb.gadgetfs.controller = "../usb"; });
  bindDescriptorAccepted = accepts (lib.recursiveUpdate selected { mobile.usb.gadgetfs.descriptors.UDC = "0x01"; });
}
