#!/bin/sh
# Two distinct, bounded markers on the early console. A missing tty0 (no VT
# console in this kernel) is a no-op: UART logging must continue regardless.
target=${SHIBA_DISPLAY_TTY:-/dev/tty0}

[ -e "$target" ] || exit 0
# Seek to the end before each marker: a regular-file test target must keep
# both messages, while a tty ignores the seek and appends normally.
exec 3>>"$target" || exit 0
printf '\nSHIBA DISPLAY 1/2: early panel marker\n' >&3 || exit 0
sleep 2
printf 'SHIBA DISPLAY 2/2: second marker before LUKS\n' >&3 || exit 0
exec 3>&-
