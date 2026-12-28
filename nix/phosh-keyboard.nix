# SPDX-License-Identifier: GPL-2.0-only
{ inputs, pkgs }:
let
  source = inputs.instantnoodle-ui;
  # Reuse the OSK namespace, layer and adapter tests without the phone-specific
  # settings overlay. The desktop and preview both use the pinned Shiba GTK.
  recipe = import (source + "/system/mobile/oneplus8/wvkbd.nix") {
    inherit inputs;
  } { inherit pkgs; inherit (pkgs) lib; };
in {
  keyboard = recipe.system.build.oneplus8Keyboard;
  adapter = pkgs.callPackage (source + "/pkgs/phosh-wvkbd-adapter") { };
  inherit (recipe) programs systemd;
  focusPatch = source + "/system/mobile/patches/phosh-osk-entry-focus.patch";
}
