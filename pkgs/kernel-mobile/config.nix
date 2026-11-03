{ lib, configFile ? ./normalized.config }:
let
  # The qualified normalized config is checked against the actual build before
  # output admission. Reading a source file avoids kernel realization by IFD.
  lines = lib.splitString "\n" (builtins.readFile configFile);
  parse = line:
    let
      set = builtins.match "(CONFIG_[A-Za-z0-9_]+)=(.*)" line;
      unset = builtins.match "# (CONFIG_[A-Za-z0-9_]+) is not set" line;
    in if set != null then { name = builtins.elemAt set 0; value = builtins.elemAt set 1; }
       else if unset != null then { name = builtins.head unset; value = "n"; }
       else null;
  values = builtins.listToAttrs (lib.filter (value: value != null) (map parse lines));
  config = values // {
    isSet = name: builtins.hasAttr ("CONFIG_" + name) values;
    getValue = name: values.${"CONFIG_" + name} or null;
    isYes = name: config.getValue name == "y";
    isNo = name: config.getValue name == "n";
    isModule = name: config.getValue name == "m";
    isEnabled = name: config.isYes name || config.isModule name;
    isDisabled = name: !config.isSet name || config.isNo name;
  };
in config
