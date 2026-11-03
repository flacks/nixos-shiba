{ inputs, authorizedKeys, mobileSource ? null, dtb ? null, configuration ? { } }:
assert authorizedKeys != [ ];
let
  packages = import ../packages.nix { inherit inputs; };
  source = if mobileSource == null then packages.mobile-ram-root-source else mobileSource;
  pkgs = import inputs.nixpkgs { system = "aarch64-linux"; };
in (import (source + "/lib/release-tools.nix") { inherit pkgs; }).evalWith {
  device = ../devices/google-shiba;
  modules = [
    {
      _module.args = {
        shibaAuthorizedKeys = authorizedKeys;
        shibaDtb = dtb;
        shibaKernel = packages.kernel-stage2-mobile;
      };
      nixpkgs.overlays = [ (import ./kernel-ccache-overlay.nix { }) ];
    }
    ../profiles/headless-ram-root.nix
    configuration
  ];
}
