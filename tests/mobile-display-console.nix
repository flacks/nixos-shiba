{ nixpkgs }:
let
  realPkgs = import nixpkgs { system = "x86_64-linux"; };
  inherit (realPkgs) lib;
  option = type: default: lib.mkOption { inherit type default; };
  boundary = {
    options = {
      mobile.boot.stage-1 = {
        earlyInitScripts = option lib.types.lines "";
      };
    };
  };
  evaluate = values: (lib.evalModules {
    specialArgs = { pkgs = realPkgs; };
    modules = [ boundary ../modules/shiba-display-console.nix { config = values; } ];
  }).config.mobile.boot.stage-1;
  off = evaluate { };
  on = evaluate { mobile.boot.stage-1.shibaDisplayConsole.enable = true; };
  markers = builtins.readFile ../profiles/shiba-display-messages.sh;
in {
  defaultOff = off.earlyInitScripts == "";
  enabled = on.earlyInitScripts;
  unchangedWhenDisabled = off.earlyInitScripts;
  # The marker script is the reviewed two-message text, byte for byte.
  embedsReviewedScript = builtins.match ".*${lib.escapeRegex markers}.*" on.earlyInitScripts != null;
  existingPreserved = (evaluate {
    mobile.boot.stage-1 = {
      earlyInitScripts = lib.mkBefore "exec 1>/dev/kmsg";
      shibaDisplayConsole.enable = true;
    };
  }).earlyInitScripts;
}
