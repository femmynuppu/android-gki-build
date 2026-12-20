#!/system/bin/sh
# shellcheck shell=sh disable=SC1091,SC2034
umask 077
export LC_ALL=C ASH_STANDALONE=1
export PATH=/system/bin:/system/xbin:/vendor/bin
unset LITTLE_CPUS
BB=/data/adb/ksu/bin/busybox
MODULES=/data/adb/modules
MODDIR=$MODULES/kyroo_13t
STATE=/data/adb/kyroo_13t
SYSROOT=''
[ "$(id -u)" = 0 ] && [ "$(getprop ro.product.device)" = aristotle ] || exit 1
[ -d "$MODDIR" ] && [ ! -L "$STATE" ] || exit 1
case "${1:-}" in
    packages)
        [ "$#" = 1 ] || exit 2
        items=$("$BB" timeout 6 pm list packages -3 --user 0) || exit 1
        # shellcheck disable=SC2016
        printf '%s\n' "$items" | "$BB" awk '
            BEGIN {printf "["}
            /^package:[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+$/ && n<600 {
                sub(/^package:/,"")
                printf "%s\"%s\"", n++ ? "," : "", $0
            }
            END {print "]"}'
        exit $? ;;
    sample|panel)
        [ "$#" = 1 ] || { [ "$#" = 2 ] && [ "$2" = brief ]; } || exit 2
        . "$MODDIR/lib/sample.sh"
        sample "$@"
        exit $? ;;
esac
mkdir -p "$STATE" && chmod 700 "$STATE" || exit 1
. "$MODDIR/lib/config.sh"
. "$MODDIR/lib/perf.sh"
. "$MODDIR/lib/monitor.sh"
. "$MODDIR/lib/memory.sh"
. "$MODDIR/lib/control.sh"
. "$MODDIR/lib/options.sh"
. "$MODDIR/lib/generate.sh"
. "$MODDIR/lib/render.sh"

start_monitor() {
    needs_monitor || return 0
    "$BB" sh "$MODDIR/kyroo.sh" watch 9>&- </dev/null >/dev/null 2>&1 &
}

locked() {
    if ! "$BB" flock -n 9; then
        case "${1:-}" in
            toggle|apply|status|clocks|profiles|save|restore|delete|generate|-g|options|heat|modes|game)
                "$BB" timeout 2 "$BB" flock 9 || { fail "KYRO sedang bekerja. Coba lagi."; return 4; } ;;
            *) fail "KYRO sedang bekerja. Coba lagi."; return 4 ;;
        esac
    fi
    case "${1:-}" in
        reset|uninstall) ;;
        *) read_options || { fail "Setelan perangkat tidak valid. Pulihkan setelan awal."; return 1; } ;;
    esac
    case "${1:-}" in
        generate|-g) [ "$#" = 1 ] && generate_profile; return ;;
        modes) shift; game_modes "$@"; return ;;
        game|options|heat)
            blocked && { fail "Modul tidak aktif atau konflik."; return 1; }
            read_config || return 1
            if [ "$1" = heat ]; then shift; set_heat "$@"; return; fi
            if [ "$1" = game ]; then shift; game_set "$@"; return; fi
            shift
            set_options "$@" >&2 && status
            return ;;
        tick)
            [ "$#" = 1 ] || return 2
            if blocked; then
                if [ -f "$STATE/render" ]; then render_sync "" || return 1; fi
                if [ -f "$STATE/page-owner" ]; then page_mode 0 || return 1; fi
                return 3
            fi
            if [ "$CARE" != 0 ]; then care_tick || : > "$STATE/problem"; fi ;;
        boot)
            [ "$#" = 1 ] || return 2
            dispatch boot || return 1
            blocked && return 0
            rm -f "$STATE/care-alert"
            if [ "$SINGLE_PAGE" = 1 ]; then page_mode 1 || { : > "$STATE/problem"; return 1; }; fi
            return 0 ;;
    esac
    dispatch "$@"
}
if [ "${1:-}" = watch ]; then
    exec 8>"$STATE/monitor.lock"
    "$BB" flock -n 8 || exit 0
    while [ -f "$MODDIR/module.prop" ]; do
        sleep 6
        # Release the monitor lock before handing back the write lock.
        # A simultaneous toggle can then start the next watcher reliably.
        (
            locked tick
            result=$?
            case "$result" in
                0|4) exit 0 ;;
                3) ;;
                *)
                    if [ -f "$STATE/render" ]; then render_sync "" || :; fi
                    : > "$STATE/problem" ;;
            esac
            "$BB" flock -u 8 || exit 1
            exit "$result"
        ) 9>"$STATE/write.lock"
        case $? in 0) ;; 3) exit 0 ;; *) exit 1 ;; esac
    done
else
    locked "$@" 9>"$STATE/write.lock"
fi
