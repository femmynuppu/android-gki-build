#!/system/bin/sh
# shellcheck shell=sh disable=SC2154,SC2034
# Read data only. A hyphen represents an empty package list on disk and on the wire.
valid_apps() {
    case "$1" in
        -) return 0 ;;
        ''|*[!A-Za-z0-9_.,]*|,*|*,|*,,*) return 1 ;;
    esac
    [ "${#1}" -le 2048 ] || return 1
    printf '%s\n' "$1" | awk -F, '
    NF > 16 {exit 1}
    {for (i=1;i<=NF;i++) if (length($i)>150 || $i !~ /^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+$/ || seen[$i]++) exit 1}'
}

valid_rules() {
    case "$1" in -) return 0 ;; ''|*[!A-Za-z0-9_:.,]*|,*|*,|*,,*) return 1 ;; esac
    [ "${#1}" -le 2800 ] || return 1
    printf '%s\n' "$1" | awk -F, '
    NF>16 {exit 1}
    {for(i=1;i<=NF;i++) {
        n=split($i,a,":")
        if((n!=3 && (n!=4 || a[4] !~ /^(game|render|both)$/)) || length(a[1])>150 || seen[a[1]]++ ||
           a[1] !~ /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/ ||
           a[2] !~ /^(stock|battery|balanced|performance|eco|custom)$/ ||
           a[3] !~ /^(inherit|60|90|120|144)$/) exit 1
    }}'
}

valid_perf() {
    if [ "$#" = 11 ]; then
        case "${11}" in 0,0,0,0) ;;
            *[!0-9,]*|'') return 1 ;;
            *) printf '%s\n' "${11}" | awk -F, 'NF!=4 {exit 1}
                 {for(i=1;i<=4;i++) if(length($i)>9 || $i !~ /^(0|[1-9][0-9]*)$/) exit 1}' || return 1 ;;
        esac
    fi
    if [ "$#" = 10 ] || [ "$#" = 11 ]; then
        valid_rules "$9" || return 1
        case "${10}" in 0|1) ;; *) return 1 ;; esac
    elif [ "$#" != 8 ]; then return 1; fi
    case "$1" in stock|battery|balanced|performance|eco|custom) ;; *) return 1 ;; esac
    case "$2" in stock|60|90|120|144) ;; *) return 1 ;; esac
    for bit in "$3" "$4" "$5" "$6" "$7"; do
        case "$bit" in 0|1) ;; *) return 1 ;; esac
    done
    valid_apps "$8"
}

valid_memory() {
    [ "$#" -eq 2 ] || return 1
    case "$1" in 4|6|8|12|24) ;; *) return 1 ;; esac
    case "$2" in ''|*[!A-Za-z0-9_-]*|-*) return 1 ;; esac
    [ "${#2}" -le 32 ]
}

set_perf() {
    PROFILE=$1 HZ=$2 TOUCH=$3 GUARD=$4 BBR=$7
    RULES=${9:--} SLEEP_MODE=${10:-0} LIMITS=${11:-0,0,0,0}
    [ "$RULES" != - ] || RULES=
}

read_config() {
    # Read retired fields only to validate older configs, previous and slots.
    set_perf stock stock 0 0 0 0 1 -
    SIZE=8 ALGO=auto MANAGED=0
    settings_file=${1:-"$STATE/config"}
    [ -e "$settings_file" ] || return 0
    [ ! -L "$settings_file" ] || return 1
    IFS=' ' read -r PROFILE HZ TOUCH GUARD old_protect old_charge BBR old_apps SIZE ALGO MANAGED RULES SLEEP_MODE LIMITS extra < "$settings_file" || return 1
    [ -z "$extra" ] || return 1
    if [ -z "$RULES$SLEEP_MODE" ]; then RULES=- SLEEP_MODE=0; fi
    LIMITS=${LIMITS:-0,0,0,0}
    valid_perf "$PROFILE" "$HZ" "$TOUCH" "$GUARD" "$old_protect" "$old_charge" "$BBR" "$old_apps" "$RULES" "$SLEEP_MODE" "$LIMITS" || return 1
    valid_memory "$SIZE" "$ALGO" || return 1
    [ "$RULES" != - ] || RULES=
    case "$MANAGED" in 0|1) ;; *) return 1 ;; esac
}

write_config() {
    # Keep the old field positions neutral for upgrades and rollback.
    printf '%s %s %s %s %s %s %s %s %s %s %s %s %s %s\n' "$PROFILE" "$HZ" "$TOUCH" "$GUARD" 0 0 "$BBR" - "$SIZE" "$ALGO" "$MANAGED" "${RULES:--}" "$SLEEP_MODE" "$LIMITS"
}

stage_config() {
    write_config > "$STATE/config.new"
}

needs_monitor() {
    [ "$HZ" != stock ] || [ "$GUARD${SLEEP_MODE:-0}$TOUCH" != 000 ] || [ -n "${RULES:-}" ] ||
        [ "${CARE:-0}${HEAT:-0}" != 00 ] || [ -f "$STATE/render" ] || [ -f "$STATE/routing" ]
}

config_json() {
    printf '{"profile":"%s","hz":"%s","touch":%s,"guard":%s,"bbr":%s,"size":%s,"algo":"%s","managed":%s,"rules":"%s","sleep":%s,"limits":"%s"}' "$PROFILE" "$HZ" "$TOUCH" "$GUARD" "$BBR" "$SIZE" "$ALGO" "$MANAGED" "$RULES" "$SLEEP_MODE" "$LIMITS"
}
