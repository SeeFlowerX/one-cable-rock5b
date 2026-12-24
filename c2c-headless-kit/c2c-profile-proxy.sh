# Auto-enable host LAN proxy in interactive shells when connected via C2C
if [ -x /usr/local/bin/c2c-proxy-helper.sh ]; then
    _c2c_px="$(/usr/local/bin/c2c-proxy-helper.sh detect 2>/dev/null)"
    if [ -n "$_c2c_px" ]; then
        export http_proxy="$_c2c_px"
        export https_proxy="$_c2c_px"
        export HTTP_PROXY="$_c2c_px"
        export HTTPS_PROXY="$_c2c_px"
        export ALL_PROXY="$_c2c_px"
        export no_proxy="127.0.0.1,localhost,10.55.0.0/24,192.168.0.0/16"
        export NO_PROXY="$no_proxy"
    fi
    unset _c2c_px
fi
