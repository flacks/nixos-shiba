# SPDX-License-Identifier: GPL-2.0-only
{ inputs, pkgs }:
let
  inherit (pkgs) lib phosh phoc gnome-text-editor gnome-settings-daemon;
  inherit (import ../../nix/phosh-keyboard.nix { inherit inputs pkgs; }) keyboard adapter;
  config = pkgs.writeText "shiba-phoc.ini" ''
    [core]
    xwayland=false
    [output:Unknown-1]
    scale=2
  '';
  # No system GNOME session or user manager on the console image.
  client = pkgs.writeShellScript "shiba-shell" ''
    ${lib.getExe adapter} --keyboard ${lib.getExe keyboard} \
      --input-method-monitor ${adapter}/libexec/phosh-wvkbd-input-method-monitor \
      -- -H 320 -L 180 &
    # Only this throwaway account has no password or persistent home.
    exec ${phosh}/libexec/phosh --unlocked
  '';
  data = lib.makeSearchPath "share" [
    phosh phoc keyboard gnome-text-editor pkgs.adwaita-icon-theme
  ];
  session = pkgs.writeShellScript "shiba-phoc" ''
    set -eu
    test "$(id -u)" != 0
    export HOME="$RUNTIME_DIRECTORY" XDG_RUNTIME_DIR="$RUNTIME_DIRECTORY"
    export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache"
    export XDG_DATA_HOME="$HOME/.local/share"
    export XDG_DATA_DIRS="${gnome-settings-daemon}/share/gsettings-schemas/${gnome-settings-daemon.name}:${data}"
    export PATH="${lib.makeBinPath [ gnome-text-editor pkgs.glib ]}:$PATH"
    export GSETTINGS_BACKEND=memory GSK_RENDERER=cairo
    export WLR_RENDERER=pixman WLR_BACKENDS=drm,libinput LIBSEAT_BACKEND=seatd
    export PHOC_DEBUG=fake-builtin PHOSH_DEBUG=fake-builtin
    export LANG=C.UTF-8

    mkdir -p "$XDG_CONFIG_HOME/fontconfig" "$XDG_DATA_HOME/applications"
    echo '<fontconfig><dir>${pkgs.dejavu_fonts}/share/fonts</dir></fontconfig>' >"$XDG_CONFIG_HOME/fontconfig/fonts.conf"
    # Start the editor with the compositor's Wayland socket in its environment.
    sed 's/^DBusActivatable=true$/DBusActivatable=false/' \
      ${gnome-text-editor}/share/applications/org.gnome.TextEditor.desktop \
      > "$XDG_DATA_HOME/applications/org.gnome.TextEditor.desktop"
    for _ in $(seq 1 60); do
      if test -S /run/seatd.sock; then
        exec dbus-run-session -- ${phoc}/bin/phoc -S -C ${config} -E ${client}
      fi
      sleep 0.25
    done
    echo "Timed out waiting for the preview seat" >&2
    exit 1
  '';
in
pkgs.writeShellScriptBin "shiba-phosh-preview" ''
  set -eu
  export PATH=/run/current-system/sw/bin
  session=${session}
  seatd=${pkgs.seatd.bin}/bin/seatd
  outputs=${pkgs.wlr-randr}/bin/wlr-randr
  ${builtins.readFile ./preview.sh}
''
