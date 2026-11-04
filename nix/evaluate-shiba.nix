{ inputs, authorizedKeys, mobileSource ? null, dtb ? null, configuration ? { },
  profile ? "ram-root", rootLayoutDigest ? null }:
assert authorizedKeys != [ ];
assert builtins.elem profile [ "ram-root" "physical-root" ];
let
  packages = import ../packages.nix { inherit inputs; };
  physical = profile == "physical-root";
  source = if mobileSource != null then mobileSource else
    (if physical then packages.mobile-physical-root-source else packages.mobile-ram-root-source);
  pkgs = import inputs.nixpkgs { system = "aarch64-linux"; };
in (import (source + "/lib/release-tools.nix") { inherit pkgs; }).evalWith {
  device = ../devices/google-shiba;
  modules = [
    {
      _module.args = {
        shibaAuthorizedKeys = authorizedKeys;
        shibaDtb = dtb;
        shibaKernel = if physical then packages.kernel-root-mobile else packages.kernel-system-mobile;
        shibaRootLayoutDigest = rootLayoutDigest;
      };
      nixpkgs.overlays = [ (import ./kernel-ccache-overlay.nix { }) ];
    }
    ../modules/physical-root.nix
    (if physical then ../profiles/headless-physical-root.nix else ../profiles/headless-ram-root.nix)
    configuration
  ];
}
