{
  cacheDir ? "/var/cache/ccache",
  maxSize ? "20G",
}:

_final: prev: {
  kernelCcacheStdenv = prev.ccacheStdenv.override {
    extraConfig = ''
      export CCACHE_DIR=${cacheDir}
      export CCACHE_UMASK=007
      export CCACHE_COMPRESS=1
      export CCACHE_COMPRESSLEVEL=1
      export CCACHE_MAXSIZE=${maxSize}
      export CCACHE_COMPILERCHECK=content
      export CCACHE_BASEDIR=/build
      export CCACHE_NOHASHDIR=1
    '';
  };
}
