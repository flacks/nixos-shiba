{ nixpkgs, mobileSource }:
let
  realPkgs = import nixpkgs { system = "x86_64-linux"; };
  inherit (realPkgs) lib;
  option = type: default: lib.mkOption { inherit type default; };
  placeholder = { type = "derivation"; outPath = "/fixture/shiba-watchdog-bridge"; };
  pkgs = realPkgs // {
    callPackage = path: _: assert builtins.isFunction (import path); placeholder;
  };
  boundary.options = {
    assertions = option (lib.types.listOf lib.types.anything) [ ];
    boot.postBootCommands = option lib.types.lines "";
    mobile.device.name = option lib.types.str "google-shiba";
    mobile.boot.stage-1 = {
      enable = option lib.types.bool true;
      stage = option lib.types.int 1;
      bootConfig = option (lib.types.attrsOf lib.types.anything) { };
      extraUtils = option (lib.types.listOf lib.types.anything) [ ];
    };
    system.nixos-init.enable = option lib.types.bool false;
    system.systemBuilderCommands = option lib.types.lines "";
    system.build = option (lib.types.attrsOf lib.types.anything) { };
    systemd.settings.Manager = option (lib.types.attrsOf lib.types.anything) { };
  };
  evaluate = values: (lib.evalModules {
    specialArgs = { inherit pkgs; };
    modules = [ boundary (mobileSource + "/modules/initrd-shiba-watchdog.nix")
      { mobile.boot.stage-1.shibaWatchdog.enable = lib.mkDefault true; }
      { config = values; } ];
  }).config;
  summarize = c: {
    failures = map (a: a.message) (lib.filter (a: !a.assertion) c.assertions);
    manager = c.systemd.settings.Manager;
    hook = c.boot.postBootCommands;
    bootConfig = c.mobile.boot.stage-1.bootConfig;
    utilities = map (p: toString p.package) c.mobile.boot.stage-1.extraUtils;
    builder = c.system.systemBuilderCommands;
    marker = if c.system.build ? shibaWatchdogHandoff
      then builtins.fromJSON c.system.build.shibaWatchdogHandoff.text else null;
  };
  boot = (import (mobileSource + "/boot/overlay/default.nix")) (realPkgs // {
    callPackage = path: _: { packageFunction = import path; };
    mobile-nixos.script-loader = placeholder;
  }) { mobile-nixos = { }; };
in {
  registered = builtins.elem (mobileSource + "/modules/initrd-shiba-watchdog.nix")
    (map toString (import (mobileSource + "/modules/module-list.nix")));
  bootPackage = boot.mobile-nixos.stage-1 ? shiba-watchdog-bridge &&
    builtins.isFunction boot.mobile-nixos.stage-1.shiba-watchdog-bridge.packageFunction;
  valid = summarize (evaluate { });
  disabled = summarize (evaluate { mobile.boot.stage-1.shibaWatchdog.enable = false; });
  noStage1 = summarize (evaluate { mobile.boot.stage-1.enable = false; });
  stage0 = summarize (evaluate { mobile.boot.stage-1.stage = 0; });
  wrongDevice = summarize (evaluate { mobile.device.name = "oneplus-instantnoodle"; });
  rustStage2 = summarize (evaluate { system.nixos-init.enable = true; });
  lateCommand = summarize (evaluate { boot.postBootCommands = lib.mkOrder 1600 "echo too-late"; });
  noHook = summarize (evaluate { boot.postBootCommands = lib.mkForce "echo lost-hook"; });
  wrongManager = summarize (evaluate { systemd.settings.Manager.RuntimeWatchdogSec = lib.mkForce "0"; });
}
