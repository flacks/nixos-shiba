# SPDX-License-Identifier: GPL-2.0-only
# Only the automatic reconnect image includes this first-stage task.
{ config, pkgs, ... }:
let
  release = config.mobile.boot.stage-1.bootConfig.shibaPhysicalRoot.kernelRelease;
in {
  mobile.boot.stage-1 = {
    bootConfig.shibaUsbReconnect.enabled = true;
    contents = [
      {
        object = pkgs.writeText "shiba-handheld-usb.sh"
          (builtins.replaceStrings [ "7.3.0-rc7-shiba-mobile-root1" ] [ release ]
            (builtins.readFile ../tools/shiba-handheld-usb.sh));
        symlink = "/etc/boot/shiba-handheld-usb.sh";
      }
    ];
    tasks = [ ../modules/stage-1/tasks/shiba-usb-reconnect-task.rb ];
  };
}
