{ nixpkgs, mobileSource }:
let
  pkgs = import nixpkgs { system = "x86_64-linux"; };
  inherit (pkgs) lib;
  option = type: default: lib.mkOption { inherit type default; };
  boundary.options.mobile.boot.stage-1 = {
    tasks = option (lib.types.listOf lib.types.anything) [ ];
    bootConfig = option (lib.types.attrsOf lib.types.anything) { };
  };
  evaluate = networking: lib.evalModules {
    specialArgs = { inherit pkgs; };
    modules = [ boundary (mobileSource + "/modules/initrd-network.nix")
      { mobile.boot.stage-1.networking = networking; } ];
  };
  summarize = value: {
    networking = value.config.mobile.boot.stage-1.networking;
    exported = value.config.mobile.boot.stage-1.bootConfig;
    tasks = map toString value.config.mobile.boot.stage-1.tasks;
  };
  defaults = evaluate { enable = true; };
  options = defaults.options.mobile.boot.stage-1.networking;
  hasOptions = options ? interface && options ? netmask && options ? dhcp.enable;
  static = {
    enable = true;
    IP = "172.16.88.2";
    hostIP = "172.16.88.1";
    interface = "usb0";
    netmask = "255.255.255.252";
    dhcp.enable = false;
  };
  accepts = values: (builtins.tryEval (builtins.deepSeq (summarize (evaluate values)) true)).success;
in {
  inherit hasOptions;
  legacy = summarize defaults;
  disabled = summarize (evaluate { });
} // lib.optionalAttrs hasOptions {
  explicit = summarize (evaluate static);
  pathInterfaceAccepted = accepts (static // { interface = "../usb0"; });
  emptyInterfaceAccepted = accepts (static // { interface = ""; });
}
