# Sourced only by the new RAM diagnostic mode. Sourcing runs no commands.
# PID1 owns fd3. The 900s limit belongs to this test harness, not the driver.

watchdog_is_owner() {
    [ "${wdt_owner:-0}" = 1 ] || return 1
    IFS=' ' read -r wdt_real_pid wdt_proc_stat </proc/self/stat || return 1
    [ "$wdt_real_pid" = 1 ]
}

watchdog_time() {
    case "$1" in ''|*[!0-9.]*|*.*.*|.*|*.) return 1 ;; esac
    wdt_seconds=${1%%.*}
    wdt_fraction=00
    case "$1" in *.*) wdt_fraction=${1#*.} ;; esac
    case "$wdt_seconds" in 0[0-9]*) return 1 ;; esac
    [ "${#wdt_seconds}" -le 9 ] && [ "${#wdt_fraction}" -eq 2 ] || return 1
    # Single decimal digits avoid shell octal interpretation of 08/09.
    wdt_tens=${wdt_fraction%?}
    wdt_ones=${wdt_fraction#?}
    wdt_now_cs=$((wdt_seconds * 100 + wdt_tens * 10 + wdt_ones))
}

watchdog_read_left() {
    [ -r "$wdt_sys/timeleft" ] && IFS= read -r wdt_left <"$wdt_sys/timeleft" || return 1
    case "$wdt_left" in ''|*[!0-9]*|0[0-9]*) return 1 ;; esac
    [ "${#wdt_left}" -le 2 ] && [ "$wdt_left" -ge 1 ] && [ "$wdt_left" -le 60 ]
}

watchdog_before_keepalive() {
    wdt_prior_cs=$wdt_now_cs
    IFS=' ' read -r wdt_clock_uptime wdt_clock_idle </proc/uptime &&
        watchdog_time "$wdt_clock_uptime" || { watchdog_stop uptime; return 1; }
    [ "$wdt_now_cs" -ge "$wdt_prior_cs" ] || { watchdog_stop regression; return 1; }
    [ "$wdt_now_cs" -lt "$wdt_deadline_cs" ] || { watchdog_stop deadline; return 1; }
    # A scheduler stall after this check can still delay the actual operation.
}

watchdog_status() {
    watchdog_is_owner || return 1
    [ -n "${wdt_run:-}" ] || return 1
    {
        printf 'owner_pid=%s\nowned=%s\nfeeding=%s\nfeeds=%s\nuptime_cs=%s\ndeadline_cs=%s\ntimeleft_before=%s\ntimeleft_after=%s\nreason=%s\n' \
            "$wdt_owner" "$wdt_owned" "$wdt_feeding" "$wdt_feeds" \
            "${wdt_now_cs:-0}" "${wdt_deadline_cs:-0}" \
            "${wdt_before:-0}" "${wdt_after:-0}" "${wdt_reason:-running}"
    } >"$wdt_run/status.new" && bb mv "$wdt_run/status.new" "$wdt_run/status"
}

watchdog_stop() {
    if [ "${wdt_owner:-0}" = 1 ] && ! watchdog_is_owner; then return 1; fi
    [ "${wdt_stopped:-0}" = 0 ] || return 1
    wdt_stopped=1
    wdt_feeding=0
    wdt_reason=$1
    emit "SHIBA_WATCHDOG_STOP owner=${wdt_owner:-0} owned=${wdt_owned:-0} feeds=${wdt_feeds:-0} reason=$wdt_reason" || :
    watchdog_status || :
    # Keep an admitted fd open: closing a nowayout fd sends an extra core ping.
    # A previously queued pre-open core timer can still deliver a residual ping.
    return 1
}

watchdog_begin() {
    if [ "${wdt_attempted:-0}" != 0 ]; then watchdog_stop second-begin; return 1; fi
    wdt_attempted=1
    wdt_owner=0
    wdt_owned=0
    wdt_feeding=0
    wdt_feeds=0
    wdt_stopped=0
    wdt_observation_count=0
    wdt_observation_failed=0
    # POSIX $$ remains the parent's PID in a subshell. Read our real PID
    # with the shell builtin, not a cat child that would report its own PID.
    IFS=' ' read -r wdt_owner wdt_proc_stat </proc/self/stat || { watchdog_stop pid; return 1; }
    [ "$wdt_owner" = 1 ] || { watchdog_stop pid; return 1; }
    [ ! -L /proc/1/fd/3 ] || { watchdog_stop occupied-fd; return 1; }
    wdt_sys=$1
    wdt_dev=$2
    wdt_run=$3
    case "$wdt_run" in /*) ;; *) watchdog_stop path; return 1 ;; esac
    bb mkdir -p "$wdt_run" || { watchdog_stop status; return 1; }
    watchdog_time "$4" || { watchdog_stop uptime; return 1; }
    wdt_last_cs=$wdt_now_cs
    wdt_deadline_cs=$((wdt_now_cs + 90000))
    wdt_observation_last_cs=$wdt_deadline_cs
    [ -c "$wdt_dev" ] && [ -r "$wdt_sys/timeleft" ] || { watchdog_stop preflight; return 1; }
    IFS= read -r wdt_identity <"$wdt_sys/identity" &&
    IFS= read -r wdt_nowayout <"$wdt_sys/nowayout" &&
    IFS= read -r wdt_timeout <"$wdt_sys/timeout" &&
    IFS= read -r -d '' wdt_compatible <"$wdt_sys/device/of_node/compatible" || { watchdog_stop preflight; return 1; }
    [ "$wdt_identity" = 'S3C2410 Watchdog' ] && [ "$wdt_nowayout" = 1 ] &&
    [ "$wdt_timeout" = 60 ] && [ "$wdt_compatible" = google,zuma-wdt ] || { watchdog_stop preflight; return 1; }
    wdt_driver=$(bb readlink -f "$wdt_sys/device/driver") || { watchdog_stop preflight; return 1; }
    [ "${wdt_driver##*/}" = s3c2410-wdt ] || { watchdog_stop preflight; return 1; }
    IFS=: read -r wdt_major wdt_minor <"$wdt_sys/dev" || { watchdog_stop preflight; return 1; }
    for wdt_number in "$wdt_major" "$wdt_minor"; do
        case "$wdt_number" in ''|*[!0-9]*|0[0-9]*) watchdog_stop preflight; return 1 ;; esac
        [ "${#wdt_number}" -le 7 ] || { watchdog_stop preflight; return 1; }
    done
    wdt_expected_dev=$(printf '%x:%x' "$wdt_major" "$wdt_minor") || { watchdog_stop preflight; return 1; }
    wdt_actual_dev=$(bb stat -c '%t:%T' "$wdt_dev") || { watchdog_stop preflight; return 1; }
    [ "$wdt_expected_dev" = "$wdt_actual_dev" ] || { watchdog_stop preflight; return 1; }
    watchdog_before_keepalive || return 1
    # command removes fatal-special-builtin behavior for a failed redirection;
    # successful exec with no command retains fd3 in this PID1 shell.
    if ! command exec 3>"$wdt_dev"; then watchdog_stop open; return 1; fi
    wdt_owned=1
    IFS= read -r wdt_state <"$wdt_sys/state" || { watchdog_stop post-open; return 1; }
    [ "$wdt_state" = active ] && watchdog_read_left && [ "$wdt_left" -ge 55 ] || { watchdog_stop post-open; return 1; }
    wdt_after=$wdt_left
    wdt_feeding=1
    watchdog_status || { watchdog_stop status; return 1; }
    emit "SHIBA_WATCHDOG_OPEN owner=$wdt_owner fd=3 timeout=60 nowayout=1 timeleft=$wdt_left deadline_cs=$wdt_deadline_cs" || { watchdog_stop emit; return 1; }
}

watchdog_tick() {
    watchdog_is_owner || return 1
    [ "${wdt_owned:-0}" = 1 ] && [ "${wdt_feeding:-0}" = 1 ] || return 1
    watchdog_time "$1" || { watchdog_stop uptime; return 1; }
    [ "$wdt_now_cs" -ge "$wdt_last_cs" ] || { watchdog_stop regression; return 1; }
    [ "$wdt_now_cs" -lt "$wdt_deadline_cs" ] || { watchdog_stop deadline; return 1; }
    IFS= read -r wdt_state <"$wdt_sys/state" &&
    IFS= read -r wdt_nowayout <"$wdt_sys/nowayout" &&
    IFS= read -r wdt_timeout <"$wdt_sys/timeout" || { watchdog_stop class; return 1; }
    [ "$wdt_state" = active ] && [ "$wdt_nowayout" = 1 ] && [ "$wdt_timeout" = 60 ] || { watchdog_stop class; return 1; }
    watchdog_read_left || { watchdog_stop timeleft; return 1; }
    wdt_before=$wdt_left
    watchdog_before_keepalive || return 1
    if ! printf '%s' '.' >&3; then watchdog_stop write; return 1; fi
    wdt_feeds=$((wdt_feeds + 1))
    watchdog_read_left || { watchdog_stop readback; return 1; }
    wdt_after=$wdt_left
    # Whole-second estimates can cross 60 -> 59 around a successful reload.
    # At a lower countdown, require an observable increase instead.
    [ "$wdt_after" -ge 55 ] || { watchdog_stop readback; return 1; }
    if [ "$wdt_after" -lt 59 ] && [ "$wdt_after" -le "$wdt_before" ]; then watchdog_stop readback; return 1; fi
    wdt_last_cs=$wdt_now_cs
    watchdog_status || { watchdog_stop status; return 1; }
    emit "SHIBA_WATCHDOG_FEED owner=$wdt_owner feeds=$wdt_feeds uptime_cs=$wdt_now_cs before=$wdt_before after=$wdt_after" || { watchdog_stop emit; return 1; }
}

watchdog_observation_fail() {
    wdt_observation_failed=1
    emit "SHIBA_WATCHDOG_OBSERVE_ERROR owner=$wdt_owner phase=$1 samples=$wdt_observation_count" || :
    return 1
}

# The new diagnostic mode calls this from PID1's existing loop. It never
# writes, opens or closes the watchdog; zero is a valid post-stop observation.
# Read fresh uptime here: the feed path can cross the deadline after its
# caller sampled uptime, so reusing the caller's value would reject this step.
watchdog_observe_after_stop() {
    watchdog_is_owner || return 1
    [ "${wdt_owned:-0}" = 1 ] && [ "${wdt_stopped:-0}" = 1 ] &&
        [ "${wdt_feeding:-1}" = 0 ] && [ "${wdt_reason:-}" = deadline ] || return 1
    [ "${wdt_observation_failed:-0}" = 0 ] &&
        [ "${wdt_observation_count:-0}" -lt 36 ] || return 1
    wdt_observation_count=$((wdt_observation_count + 1))
    IFS=' ' read -r wdt_observation_uptime wdt_observation_idle </proc/uptime &&
        watchdog_time "$wdt_observation_uptime" || { watchdog_observation_fail uptime; return 1; }
    [ "$wdt_now_cs" -ge "$wdt_deadline_cs" ] &&
        [ "$wdt_now_cs" -ge "${wdt_observation_last_cs:-$wdt_deadline_cs}" ] || {
        watchdog_observation_fail regression; return 1;
    }
    wdt_observation_last_cs=$wdt_now_cs
    IFS= read -r wdt_state <"$wdt_sys/state" &&
    IFS= read -r wdt_nowayout <"$wdt_sys/nowayout" &&
    IFS= read -r wdt_timeout <"$wdt_sys/timeout" || { watchdog_observation_fail class; return 1; }
    [ "$wdt_state" = active ] && [ "$wdt_nowayout" = 1 ] &&
        [ "$wdt_timeout" = 60 ] || { watchdog_observation_fail class; return 1; }
    IFS= read -r wdt_observed_left <"$wdt_sys/timeleft" || { watchdog_observation_fail read; return 1; }
    case "$wdt_observed_left" in ''|*[!0-9]*|0[0-9]*) watchdog_observation_fail value; return 1 ;; esac
    [ "${#wdt_observed_left}" -le 2 ] && [ "$wdt_observed_left" -le 60 ] || {
        watchdog_observation_fail value; return 1;
    }
    emit "SHIBA_WATCHDOG_OBSERVE owner=$wdt_owner owned=$wdt_owned feeding=$wdt_feeding feeds=$wdt_feeds sample=$wdt_observation_count uptime_cs=$wdt_now_cs timeleft=$wdt_observed_left" || {
        watchdog_observation_fail emit; return 1;
    }
}
