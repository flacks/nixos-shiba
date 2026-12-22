# SPDX-License-Identifier: GPL-2.0-only
# Opt-in developer convenience. An unlocked bootloader cannot authenticate this image.
{ lib, pkgs, ... }:
let
  client = pkgs.callPackage ../pkgs/keymint-info { developmentRoot = true; };
in {
  imports = [ ./handheld-usb-reconnect.nix ./handheld-luks-recovery.nix ];
  boot.initrd.luks.devices.mobile-root.fallbackToPassword = true;
  mobile.boot.stage-1 = {
    shibaPhysicalRoot.developmentUnlock = true;
    bootConfig.shibaDevelopmentRoot.enabled = true;
    luks.unlockProviders.mobile-root.command = [
      "/bin/sh" "/etc/boot/shiba-keymint-root.sh" "open"
    ];
    extraUtils = lib.mkAfter [{ package = lib.getBin pkgs.jq; binaries = [ "jq" ]; }];
    contents = [
      { object = "${client}/bin/shiba-keymint-root"; symlink = "/bin/shiba-keymint-root"; }
      {
        object = pkgs.writeText "shiba-keymint-root.sh" (builtins.readFile ../tools/shiba-keymint-root.sh);
        symlink = "/etc/boot/shiba-keymint-root.sh";
      }
    ];
  };
}
