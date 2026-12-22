# SPDX-License-Identifier: GPL-2.0-only
# Temporary USB boot only. Keep the real root exclusively passphrase-based.
{ pkgs, ... }:
let
  client = pkgs.callPackage ../pkgs/keymint-info { disposable = true; };
  script = name: {
    object = pkgs.writeText name (builtins.readFile (../tools + "/${name}"));
    symlink = "/etc/boot/${name}";
  };
in {
  imports = [
    ./handheld-usb-reconnect.nix
    ./handheld-luks-recovery.nix
  ];
  boot.initrd.luks.devices.shiba-km-ram = {
    device = "/dev/loop0";
    allowDiscards = false;
    bypassWorkqueues = false;
    fallbackToPassword = true;
  };
  mobile.boot.stage-1 = {
    bootConfig.shibaKeymintStage.enabled = true;
    luks.unlockProviders.shiba-km-ram.command = [
      "/bin/sh" "/etc/boot/shiba-keymint-stage.sh" "open"
    ];
    contents = [
      {
        object = "${client}/bin/shiba-keymint-test";
        symlink = "/bin/shiba-keymint-test";
      }
    ] ++ map script [
      "crypto-ram-policy.sh" "crypto-ram-device.sh"
      "shiba-keymint-ram.sh" "shiba-keymint-stage.sh"
    ];
    tasks = [ ../modules/stage-1/tasks/shiba-keymint-stage-task.rb ];
  };
}
