{ config, lib, ... }:
let
  cfg = config.mobile.boot.stage-1.shibaDisplayConsole;
in {
  options.mobile.boot.stage-1.shibaDisplayConsole = {
    enable = lib.mkEnableOption "early visible console on the inherited Shiba panel";
  };
  config = lib.mkIf cfg.enable {
    mobile.boot.stage-1.earlyInitScripts = lib.mkAfter ''
      ${builtins.readFile ../profiles/shiba-display-messages.sh}
    '';
  };
}
