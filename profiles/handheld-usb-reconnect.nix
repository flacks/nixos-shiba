# SPDX-License-Identifier: GPL-2.0-only
# Only the automatic reconnect image includes this first-stage task.
{ pkgs, ... }:
{
  mobile.boot.stage-1 = {
    bootConfig.shibaUsbReconnect.enabled = true;
    contents = [
      {
        object = pkgs.writeText "shiba-handheld-usb.sh" (builtins.readFile ../tools/shiba-handheld-usb.sh);
        symlink = "/etc/boot/shiba-handheld-usb.sh";
      }
    ];
    tasks = [ ../modules/stage-1/tasks/shiba-usb-reconnect-task.rb ];
  };
}
