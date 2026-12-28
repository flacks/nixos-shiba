# SPDX-License-Identifier: GPL-2.0-only
# Run in the foreground over the pinned USB connection.
fail() { echo "$*" >&2; exit 1; }

test "$#" = 0 || fail "This command takes no arguments"
test "$(id -u)" = 0 || fail "Run the launcher as root on the handset"
test "$(cat /sys/class/tty/tty0/active)" = tty1 || fail "Expected the console on tty1"
test -c /dev/tty8 && test -c /dev/input/event0 || fail "Missing tty8 or touchscreen"
test "$(cat /sys/class/drm/card0-Unknown-1/modes)" = 1080x2400 || fail "Unexpected panel"
test ! -e /run/seatd.sock && test ! -e /run/shiba-ui || fail "Seat or preview already in use"
if getent passwd shiba-ui >/dev/null || getent group shiba-ui >/dev/null; then
  fail "Preview identity already in use"
fi
for name in getty@tty8.service shiba-ui.service shiba-seat.service shiba-back.timer; do
  if systemctl is-active --quiet "$name"; then fail "$name is in use"; fi
done

# Also return to the console if the host goes away or the launcher is killed.
systemd-run -q --unit=shiba-back --on-active=195s --collect /run/current-system/sw/bin/chvt 1
cleanup() {
  trap - EXIT
  systemctl stop shiba-ui.service 2>/dev/null || :
  systemctl stop shiba-seat.service 2>/dev/null || :
  chvt 1
  systemctl stop shiba-back.timer 2>/dev/null || :
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

systemd-run -q --unit=shiba-ui --collect \
  -p DynamicUser=yes -p User=shiba-ui -p TTYPath=/dev/tty8 \
  -p TTYReset=yes -p TTYVTDisallocate=yes -p StandardInput=tty-fail \
  -p StandardOutput=journal -p StandardError=journal \
  -p RuntimeDirectory=shiba-ui -p RuntimeDirectoryMode=0700 \
  -p RuntimeMaxSec=180s -p TimeoutStopSec=5s -p LimitCORE=0 \
  -p RestrictAddressFamilies="AF_UNIX AF_NETLINK" \
  -E PATH="$PATH" -E XDG_SESSION_TYPE=wayland -E XDG_SESSION_DESKTOP=phosh \
  -E XDG_CURRENT_DESKTOP=Phosh:GNOME "$session"

# Let systemd allocate the temporary group before seatd looks it up.
for _ in $(seq 1 40); do
  if getent group shiba-ui >/dev/null; then break; fi
  sleep 0.1
done
getent group shiba-ui >/dev/null || fail "Missing temporary group"
chvt 8
systemd-run -q --unit=shiba-seat --collect \
  -p BindsTo=shiba-ui.service -p After=shiba-ui.service \
  -p RuntimeMaxSec=185s -p TimeoutStopSec=5s "$seatd" -g shiba-ui

for _ in $(seq 1 60); do
  if test -S /run/shiba-ui/wayland-0; then break; fi
  systemctl is-active --quiet shiba-ui || fail "Preview exited during startup"
  sleep 0.25
done
runuser -u shiba-ui -- env XDG_RUNTIME_DIR=/run/shiba-ui WAYLAND_DISPLAY=wayland-0 \
  timeout 5 "$outputs"
echo "Temporary session on tty8. Returning to tty1 within three minutes."
while systemctl is-active --quiet shiba-ui; do sleep 1; done
