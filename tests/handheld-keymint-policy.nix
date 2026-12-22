# SPDX-License-Identifier: GPL-2.0-only
# Evaluate the actual touch profile and module assertions without building
# images, connecting to a phone or including a physical layout fingerprint.
let
  flake = builtins.getFlake ("git+file://" + builtins.getEnv "PWD" + "?shallow=1");
  publicKey = builtins.readFile (builtins.getEnv "SHIBA_PUBLIC_KEY");
  evaluate = profile: addRootProvider:
    let
      inherit (import ../nix/evaluate-shiba.nix {
        inherit (flake) inputs;
        profile = "physical-root-touch";
        authorizedKeys = [ publicKey ];
        rootLayoutDigest = builtins.concatStringsSep "" (builtins.genList (_: "a") 64);
        configuration = {
          imports = [ profile ];
        } // (if addRootProvider then {
          mobile.boot.stage-1.luks.unlockProviders.mobile-root.command = [ "/bin/false" ];
        } else { });
      }) config;
    in {
      providers = builtins.attrNames config.mobile.boot.stage-1.bootConfig.luksUnlockProviders;
      failures = map (a: a.message) (builtins.filter (a: !a.assertion) config.assertions);
    };
  check = profile: providers:
    let
      normal = evaluate profile false;
      prohibited = evaluate profile true;
    in
    assert normal == { inherit providers; failures = [ ]; };
    assert prohibited.providers == [ "mobile-root" ] ++ providers;
    assert prohibited.failures == [ "Shiba does not yet have a qualified hardware unlock provider." ];
    true;
  development = evaluate ../profiles/handheld-development-root.nix false;
  withoutRecovery = evaluate ({ lib, ... }: {
    imports = [ ../profiles/handheld-development-root.nix ];
    boot.initrd.luks.devices.mobile-root.fallbackToPassword = lib.mkForce false;
  }) false;
  differentCommand = evaluate ({ lib, ... }: {
    imports = [ ../profiles/handheld-development-root.nix ];
    mobile.boot.stage-1.luks.unlockProviders.mobile-root.command = lib.mkForce [ "/bin/false" ];
  }) false;
in
assert check ../profiles/handheld-usb-reconnect.nix [ ];
assert check ../profiles/handheld-keymint-stage.nix [ "shiba-km-ram" ];
assert development == { providers = [ "mobile-root" ]; failures = [ ]; };
assert withoutRecovery.failures != [ ] && differentCommand.failures != [ ];
"Only the development USB profile accepts the fixed provider with recovery"
