{ inputs, authorizedKeys, mobileSource ? null, dtb ? null, configuration ? { },
  profile ? "ram-root", rootLayoutDigest ? null, stableHandheld ? false }:
assert authorizedKeys != [ ];
assert !stableHandheld || profile == "physical-root-touch";
assert builtins.elem profile [ "ram-root" "physical-root" "physical-root-touch" ];
let
  packages = import ../packages.nix { inherit inputs; };
  touch = profile == "physical-root-touch";
  physical = touch || profile == "physical-root";
  source = if mobileSource != null then mobileSource else
    (if touch then packages.mobile-touch-root-source
     else if physical then packages.mobile-physical-root-source else packages.mobile-ram-root-source);
  pkgs = import inputs.nixpkgs { system = "aarch64-linux"; };
  # The display console reserves ABL's splash buffer and describes it to
  # simpledrm; the merged tree is the boot image DTB for this profile.
  displayDtb = pkgs.callPackage ../pkgs/dtb-display-console {
    baseDtb = dtb;
  };
in (import (source + "/lib/release-tools.nix") { inherit pkgs; }).evalWith {
  device = ../devices/google-shiba;
  modules = [
    {
      _module.args = {
        shibaAuthorizedKeys = authorizedKeys;
        shibaPhoshKeyboard = import ./phosh-keyboard.nix { inherit inputs pkgs; };
        shibaDtb = if physical then displayDtb else dtb;
        shibaKernel = if stableHandheld then packages.kernel-handheld-stable-mobile
          else if touch then packages.kernel-handheld-mobile
          else if physical then packages.kernel-display-console-mobile
          else packages.kernel-system-mobile;
        shibaRootLayoutDigest = rootLayoutDigest;
      };
      nixpkgs.overlays = [ (import ./kernel-ccache-overlay.nix { }) ];
    }
    ../modules/physical-root.nix
    (if physical then ../profiles/headless-physical-root.nix else ../profiles/headless-ram-root.nix)
    ({ lib, pkgs, ... }:
    let
      # The initrd builder follows whole store closures. Copy only the
      # quirks data, without the tools, C library and locales in libinput.
      quirks = pkgs.runCommand "shiba-input-quirks" { } ''
        mkdir -p "$out"
        cp ${pkgs.mobile-nixos.stage-1.libinput.out}/share/libinput/*.quirks "$out/"
      '';
    in lib.mkIf touch {
      mobile.boot.stage-1 = {
        gui.enable = lib.mkForce true;
        luks.passwordInput = lib.mkForce "gui-or-ssh";
        contents = [
          {
            object = quirks;
            symlink = "/etc/libinput/quirks";
          }
        ];
        environment.LIBINPUT_QUIRKS_DIR = "/etc/libinput/quirks";
      };
    })
    configuration
  ];
}
