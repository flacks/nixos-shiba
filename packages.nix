{ inputs }:
let
  pkgs = import inputs.nixpkgs {
    system = "aarch64-linux";
    overlays = [ (import ./nix/kernel-ccache-overlay.nix { }) ];
  };
in {
  kernel-config = pkgs.callPackage ./pkgs/kernel { kernelSrc = inputs.linux-shiba; };
  kernel = pkgs.callPackage ./pkgs/kernel {
    kernelSrc = inputs.linux-shiba;
    configOnly = false;
  };
}
