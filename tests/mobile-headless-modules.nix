{ nixpkgs, mobileSource }:
let
  realPkgs = import nixpkgs { system = "x86_64-linux"; };
  inherit (realPkgs) lib;
  inherit (lib) mkOption types;
  placeholder = name: { type = "derivation"; inherit name; outPath = "/fixture/${name}"; };
  pkgs = realPkgs // {
    mobile-nixos.stage-1 = lib.genAttrs
      [ "boot-error" "boot-splash" "boot-recovery-menu" "boot-luks-unlock" ] placeholder;
  };
  option = type: default: mkOption { inherit type default; };
  boundary = {
    options = {
      assertions = option (types.listOf types.anything) [ ];
      boot.initrd.luks = option (types.attrsOf types.anything) { };
      mobile.device.name = option types.str "shiba-headless-model";
      mobile.boot.stage-1 = {
        enable = option types.bool true;
        bootConfig = option (types.attrsOf types.anything) { };
        tasks = option (types.listOf types.anything) [ ];
        contents = option (types.listOf types.anything) [ ];
        extraUtils = option (types.listOf types.anything) [ ];
        environment = option (types.attrsOf types.str) { };
        networking = option (types.attrsOf types.anything) { enable = true; IP = "192.0.2.2"; };
        kernel.modules = option (types.listOf types.str) [ ];
        kernel.additionalModules = option (types.listOf types.str) [ ];
      };
    };
  };
  base = {
    boot.initrd.luks = {
      devices.mobile-root = { device = "/dev/test"; fallbackToPassword = true; };
      forceLuksSupportInInitrd = false;
      cryptoModules = [ ];
    };
  };
  evaluate = values: lib.evalModules {
    specialArgs = { inherit pkgs; };
    modules = [
      boundary
      (mobileSource + "/modules/luks.nix")
      (mobileSource + "/modules/initrd-boot-gui.nix")
      (mobileSource + "/modules/initrd-ssh.nix")
      { config = lib.recursiveUpdate base values; }
    ];
  };
  legacy = evaluate { };
  hasInput = legacy.options.mobile.boot.stage-1.luks ? passwordInput;
  summarize = value:
    let c = value.config; in {
      failures = map (a: a.message) (lib.filter (a: !a.assertion) c.assertions);
      mode = c.mobile.boot.stage-1.bootConfig.luksPasswordInput or null;
      paths = map (entry: entry.symlink) c.mobile.boot.stage-1.contents;
    };
  ssh = {
    mobile.boot.stage-1 = {
      gui.enable = false;
      luks.passwordInput = "ssh";
      ssh = { enable = true; authorizedKeys = [ "ssh-ed25519 fixture-only" ]; };
    };
  };
  bootPackages = (import (mobileSource + "/boot/overlay/default.nix"))
    (realPkgs // {
      callPackage = path: _: { packageFunction = import path; };
      mobile-nixos.script-loader = placeholder "loader";
    }) { mobile-nixos = { }; };
  hasApplet = bootPackages.mobile-nixos.stage-1 ? boot-luks-unlock;
in {
  hasPasswordInput = hasInput;
  inherit hasApplet;
} // lib.optionalAttrs hasApplet {
  appletIsFunction = builtins.isFunction bootPackages.mobile-nixos.stage-1.boot-luks-unlock.packageFunction;
} // lib.optionalAttrs hasInput {
  legacy = summarize legacy;
  valid = summarize (evaluate ssh);
  noSsh = summarize (evaluate (lib.recursiveUpdate ssh { mobile.boot.stage-1.ssh.enable = false; }));
  noKeys = summarize (evaluate (lib.recursiveUpdate ssh { mobile.boot.stage-1.ssh.authorizedKeys = [ ]; }));
  unauthenticated = summarize (evaluate (lib.recursiveUpdate ssh {
    mobile.boot.stage-1.ssh = { authorizedKeys = [ ]; allowUnauthenticated = true; };
  }));
  guiOn = summarize (evaluate (lib.recursiveUpdate ssh { mobile.boot.stage-1.gui.enable = true; }));
}
