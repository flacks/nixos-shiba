# Mobile's logging prelude has mounted devtmpfs. MRuby initializes all three
# standard streams before running any Ruby, even when Linux had no console.
# Keep the headless UART log available through printk while preserving valid IO.
exec 0</dev/null 1>/dev/kmsg 2>&1
