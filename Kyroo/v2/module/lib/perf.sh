#!/system/bin/sh
# KernelSU runs this library in BusyBox ash, which supports local variables.
# shellcheck disable=SC3043
# KYRO v2 reversible performance controls.
# This file is intended to be sourced by the module service and WebUI bridge.

: "${STATE:=/data/adb/kyroo_13t}"
: "${SYSROOT:=}"
: "${PROFILE:=balanced}"
: "${HZ:=stock}"
: "${TOUCH:=0}"
: "${GUARD:=0}"

_kyroo_perf_path() {
    case "${SYSROOT:-}" in
        ""|/) printf '%s\n' "$1" ;;
        *) printf '%s%s\n' "${SYSROOT%/}" "$1" ;;
    esac
}

_kyroo_uint() {
    case "${1:-}" in
        ""|*[!0-9]*) return 1 ;;
        *) return 0 ;;
    esac
}

_kyroo_norm_uint() {
    local value
    value=$(printf '%s' "${1:-}" | tr -d '[:space:]')
    _kyroo_uint "$value" || return 1
    value=$(printf '%s\n' "$value" | sed 's/^0*//')
    [ -n "$value" ] || value=0
    printf '%s\n' "$value"
}

_kyroo_read_uint() {
    local value
    [ -r "$1" ] || return 1
    value=$(cat "$1" 2>/dev/null | tr -d '[:space:]')
    _kyroo_uint "$value" || return 1
    printf '%s\n' "$(_kyroo_norm_uint "$value")"
}

_kyroo_state_init() {
    [ -n "${STATE:-}" ] || return 1
    [ ! -L "$STATE" ] || return 1
    mkdir -p "$STATE/original" 2>/dev/null || return 1
    [ ! -L "$STATE/original" ] || return 1
    chmod 0700 "$STATE" "$STATE/original" 2>/dev/null || true
    return 0
}

_kyroo_save_once() {
    local key value target tmp
    key=$1
    value=$2
    case "$key" in
        *[!A-Za-z0-9_.-]*|"") return 1 ;;
    esac
    _kyroo_state_init || return 1
    target="$STATE/original/$key"
    [ ! -L "$target" ] || return 1
    [ -e "$target" ] && return 0
    tmp="$target.$$"
    (umask 077; printf '%s\n' "$value" > "$tmp") || return 1
    mv -f "$tmp" "$target" 2>/dev/null || { rm -f "$tmp"; return 1; }
    chmod 0600 "$target" 2>/dev/null || true
}

_kyroo_saved() {
    local key
    key=$1
    case "$key" in
        *[!A-Za-z0-9_.-]*|"") return 1 ;;
    esac
    [ -r "$STATE/original/$key" ] || return 1
    cat "$STATE/original/$key" 2>/dev/null
}

_kyroo_frequency_list() {
    local file list
    file=$1
    [ -r "$file" ] || return 1
    # sysfs lists are whitespace separated integers; reject any other token.
    list=$(cat "$file" 2>/dev/null) || return 1
    case "$list" in *[!0-9[:space:]]*) return 1 ;; esac
    [ -n "$(printf '%s' "$list" | tr -d '[:space:]')" ] || return 1
    printf '%s\n' "$list"
}

_kyroo_policy_root() {
    _kyroo_perf_path /sys/devices/system/cpu/cpufreq
}

_kyroo_cpu_supported() {
    local root policy
    root=$(_kyroo_policy_root)
    for policy in "$root"/policy*; do
        [ -d "$policy" ] || continue
        [ -n "$(_kyroo_read_uint "$policy/scaling_max_freq")" ] || continue
        [ -n "$(_kyroo_frequency_list "$policy/scaling_available_frequencies")" ] || continue
        return 0
    done
    return 1
}

_kyroo_gpu_nodes() {
    local root node name reported lower base
    root=$(_kyroo_perf_path /sys/class/devfreq)
    for node in "$root"/*; do
        [ -d "$node" ] || continue
        name=$(basename "$node")
        if [ -r "$node/name" ]; then
            reported=$(cat "$node/name" 2>/dev/null | tr -d '\r\n')
            [ -n "$reported" ] && name=$reported
        fi
        lower=$(printf '%s' "$name" | tr '[:upper:]' '[:lower:]')
        case "$lower" in
            *gpu*|*mali*) ;;
            *) continue ;;
        esac
        [ -n "$(_kyroo_read_uint "$node/max_freq")" ] || continue
        [ -n "$(_kyroo_frequency_list "$node/available_frequencies")" ] || continue
        # Only names that can safely be used in a state filename are returned.
        base=$(basename "$node")
        case "$base" in *[!A-Za-z0-9_.-]*|"") continue ;; esac
        printf '%s\n' "$node"
    done
}

_kyroo_gpu_supported() {
    [ -n "$(_kyroo_gpu_nodes)" ]
}

_kyroo_display_mode_text() {
    command -v dumpsys >/dev/null 2>&1 || return 1
    # Restrict parsing to the display mode inventory; active-state diagnostics
    # elsewhere in dumpsys are not evidence that a rate can be selected.
    if command -v timeout >/dev/null 2>&1; then
        timeout 3 dumpsys display 2>/dev/null
    elif command -v toybox >/dev/null 2>&1; then
        toybox timeout 3 dumpsys display 2>/dev/null
    else
        return 1
    fi | awk '

        /[Ss]upported[Mm]odes/ { capture = 1 }
        capture {
            print
            if (!started) {
                rest = $0
                if (index(rest, "[") > 0) {
                    started = 1
                    depth = gsub(/\[/, "", rest) - gsub(/\]/, "", rest)
                }
            } else {
                rest = $0
                depth += gsub(/\[/, "", rest) - gsub(/\]/, "", rest)
            }
            if (started && depth <= 0) exit
        }
    '
}

_kyroo_available_hz() {
    _kyroo_display_mode_text | awk '
        {
            while (match($0,/fps[[:space:]]*=[[:space:]]*[0-9]+([.][0-9]+)?/)) {
                rate=substr($0,RSTART,RLENGTH)
                $0=substr($0,RSTART+RLENGTH)
                sub(/^.*=/,"",rate)
                supported[int(rate+0.5)]=1
            }
        }
        END {
            n=split("60 90 120 144",allowed," ")
            for (i=1;i<=n;i++) if (supported[allowed[i]]) print allowed[i]
        }
    ' | tr '\n' ' '
}

_kyroo_refresh_json_array() {
    local available candidate first
    available=${1:-}
    first=1
    printf '['
    for candidate in $available; do
        case "$candidate" in 60|90|120|144) ;; *) continue ;; esac
        if [ "$first" = 1 ]; then
            printf '%s' "$candidate"
            first=0
        else
            printf ',%s' "$candidate"
        fi
    done
    printf ']'
}

_kyroo_setting_get() {
    command -v settings >/dev/null 2>&1 || return 1
    local setting scope
    scope=system
    if [ "$1" = miui_refresh_rate ]; then scope=secure; fi
    setting=$(settings get "$scope" "$1" 2>/dev/null) || return 1
    [ -n "$setting" ] || return 1
    printf '%s' "$setting"
}

_kyroo_setting_restore() {
    local key saved current scope
    key=$1
    scope=system
    if [ "$key" = miui_refresh_rate ]; then scope=secure; fi
    saved=$(_kyroo_saved "display_$key") || return 0
    case "$saved" in
        null|"") settings delete "$scope" "$key" >/dev/null 2>&1 || return 1; saved=null ;;
        *[!0-9.]*|*.*.*) return 1 ;;
        *) settings put "$scope" "$key" "$saved" >/dev/null 2>&1 || return 1 ;;
    esac
    current=$(_kyroo_setting_get "$key") || return 1
    [ "$current" = "$saved" ]
}

_kyroo_display_restore() {
    local result
    command -v settings >/dev/null 2>&1 || return 0
    result=0
    _kyroo_setting_restore miui_refresh_rate || result=1
    _kyroo_setting_restore peak_refresh_rate || result=1
    _kyroo_setting_restore min_refresh_rate || result=1
    return "$result"
}

_kyroo_apply_display() {
    local key current available_hz cap keys value scope
    [ "${HZ:-stock}" = stock ] && { _kyroo_display_restore; return $?; }
    available_hz=${1:-}
    case " $available_hz " in *" $HZ "*) ;; *) return 1 ;; esac
    command -v settings >/dev/null 2>&1 || return 1

    cap=$(_kyroo_setting_get thermal_limit_refresh_rate) || cap=null
    case "$cap" in
        60|90|120|144)
            if [ "$cap" -lt "$HZ" ]; then
                printf '%s\n' "$HZ" > "$STATE/display_pending"
                return $?
            fi ;;
    esac
    keys='min_refresh_rate peak_refresh_rate'
    # On this HyperOS build only Secure.miui_refresh_rate changed the MIUI vote.
    current=$(_kyroo_setting_get miui_refresh_rate) || current=null
    case "$current" in 0|60|90|120|144) keys="$keys miui_refresh_rate" ;; esac
    for key in $keys; do
        current=$(_kyroo_setting_get "$key") || return 1
        case "$current" in
            null|"") ;;
            *[!0-9.]*|*.*.*) return 1 ;;
        esac
        _kyroo_save_once "display_$key" "$current" || return 1
    done

    for key in $keys; do
        case "$key" in
            miui_refresh_rate) scope=secure value=$HZ ;;
            *) scope=system value="$HZ.0" ;;
        esac
        if ! settings put "$scope" "$key" "$value" >/dev/null 2>&1; then
            _kyroo_display_restore
            return 1
        fi
    done
    for key in $keys; do
        current=$(_kyroo_setting_get "$key") || { _kyroo_display_restore; return 1; }
        if ! awk -v a="$current" -v e="$HZ" 'BEGIN { if (a !~ /^[0-9]+([.][0-9]+)?$/) exit 1; d=(a+0)-e; if (d<0) d=-d; exit (d <= 0.05) ? 0 : 1 }'; then
            _kyroo_display_restore
            return 1
        fi
    done
    if [ -e "$STATE/display_pending" ]; then rm -f "$STATE/display_pending"; fi
    return 0
}

_kyroo_select_frequency() {
    local freqs baseline percent minimum cap best freq
    # args: available-list baseline-max minimum-max-percent
    freqs=$1
    baseline=$2
    percent=$3
    minimum=${4:-0}
    cap=$((baseline * percent / 100))
    best=0
    for freq in $freqs; do
        _kyroo_uint "$freq" || continue
        [ "$freq" -ge "$minimum" ] || continue
        [ "$freq" -le "$cap" ] || continue
        [ "$freq" -gt "$best" ] && best=$freq
    done
    [ "$best" -gt 0 ] || return 1
    printf '%s\n' "$best"
}

_kyroo_write_verified() {
    local node value actual
    node=$1
    value=$2
    _kyroo_uint "$value" || return 1
    printf '%s\n' "$value" > "$node" 2>/dev/null || return 1
    actual=$(_kyroo_read_uint "$node") || return 1
    [ "$actual" = "$value" ]
}

# Only expose the four frequency domains verified on aristotle. Raw driver units
# are kHz for cpufreq and Hz for Mali. No path comes from WebUI parameters.
_kyroo_domain() {
    case "$1" in
        0|4|7)
            clock_dir=$(_kyroo_policy_root)/policy$1
            clock_prefix=$clock_dir/scaling_
            clock_key=cpu_policy$1 ;;
        gpu)
            clock_dir=$(_kyroo_perf_path /sys/class/devfreq/13000000.mali)
            clock_prefix=$clock_dir/
            clock_key=gpu_mali ;;
        *) return 1 ;;
    esac
    clock_max=${clock_prefix}max_freq
    clock_min=${clock_prefix}min_freq
    clock_steps=${clock_prefix}available_frequencies
}

# A saved cap is ours only within the same kernel boot and while its
# readback still matches. Never take ownership of Alpha 6's old snapshots.
_kyroo_clock_session() {
    local file
    file=$(_kyroo_perf_path /proc/sys/kernel/random/boot_id)
    if [ -r "$file" ]; then
        read -r clock_session < "$file" || return 1
        case "$clock_session" in ''|*[!A-Fa-f0-9-]*) return 1 ;; esac
    elif [ -n "$SYSROOT" ]; then
        clock_session=fixture
    else
        return 1
    fi
}

_kyroo_clock_owned() {
    local original applied session
    [ -f "$1" ] && [ ! -L "$1" ] || return 1
    read -r original applied session < "$1" || return 1
    [ "$session" = "$clock_session" ] && [ "$applied" = "$2" ] || return 1
    _kyroo_uint "$original" && _kyroo_uint "$applied" && [ "$original" -ge "$applied" ] || return 1
    printf '%s' "$original"
}

clock_tables() {
    local id sep current ceiling
    _kyroo_clock_session || return 1
    sep=''
    printf '['
    for id in 0 4 7 gpu; do
        _kyroo_domain "$id" || return 1
        printf '%s' "$sep"
        sep=,
        if [ ! -r "$clock_min" ] || [ ! -w "$clock_max" ] || [ ! -r "$clock_steps" ]; then
            printf 'null'
            continue
        fi
        read -r current < "$clock_max" || return 1
        ceiling=$(_kyroo_clock_owned "$STATE/clock_$clock_key" "$current") || ceiling=$current
        awk -v ceiling="$ceiling" -v observed="$current" '
            FILENAME==ARGV[1] {min=$1; next}
            FILENAME==ARGV[2] {max=$1; next}
            {for (i=1;i<=NF;i++) {
                if ($i !~ /^[1-9][0-9]*$/ || length($i)>9) invalid=1
                if ($i+0>=min+0) list=list (list?",":"") $i
            }}
            END {
                if(invalid || !list || min !~ /^[0-9]+$/ || max !~ /^[1-9][0-9]*$/ || min+0>max+0) print "null"
                else printf "{\"max\":%s,\"ceiling\":%s,\"steps\":[%s]}",max,(max==observed?ceiling:max),list
            }' "$clock_min" "$clock_max" "$clock_steps" || return 1
    done
    printf ']\n'
}

_kyroo_limit() {
    local rest
    rest=${LIMITS:-0,0,0,0}
    case "$1" in
        0) ;;
        4) rest=${rest#*,} ;;
        7) rest=${rest#*,}; rest=${rest#*,} ;;
        gpu) rest=${rest##*,} ;;
        *) return 1 ;;
    esac
    printf '%s' "${rest%%,*}"
}

_kyroo_validate_limits() {
    local id requested list
    [ "${LIMITS:-0,0,0,0}" != 0,0,0,0 ] || return 1
    for id in 0 4 7 gpu; do
        requested=$(_kyroo_limit "$id") || return 1
        [ "$requested" != 0 ] || continue
        _kyroo_domain "$id" && [ -w "$clock_max" ] && [ -r "$clock_min" ] || return 1
        list=$(_kyroo_frequency_list "$clock_steps") || return 1
        printf '%s\n' "$list" | awk -v n="$requested" '{for(i=1;i<=NF;i++) if($i==n) found=1} END{exit !found}' || return 1
    done
}

# Keep a pair (pre-KYRO maximum, verified request) while we own a cap.
# If another controller changes it, never replay an obsolete saved maximum.
_kyroo_clock_apply() {
    local mode id record current baseline percent minimum freqs target requested
    mode=$1 id=$2
    _kyroo_domain "$id" || return 1
    record=$STATE/clock_$clock_key
    [ ! -L "$record" ] || return 1
    requested=0
    if [ "$mode" = custom ]; then requested=$(_kyroo_limit "$id") || return 1; fi
    if [ ! -e "$record" ] && [ "$requested" = 0 ]; then
        case "$mode" in eco|balanced|battery) ;; *) return 0 ;; esac
    fi
    if [ ! -e "$clock_max" ]; then
        [ "$requested" = 0 ] && [ ! -e "$record" ]
        return $?
    fi
    _kyroo_clock_session || return 1
    current=$(_kyroo_read_uint "$clock_max") || return 1
    if ! baseline=$(_kyroo_clock_owned "$record" "$current"); then
        if [ -e "$record" ]; then rm -f "$record" || return 1; fi
        baseline=$current
    fi
    target=$baseline
    case "$mode" in
        eco) percent=55 ;;
        battery) percent=70 ;;
        balanced) percent=85 ;;
        *) percent=100 ;;
    esac
    if [ "$percent" -lt 100 ] || [ "$requested" != 0 ]; then
        minimum=$(_kyroo_read_uint "$clock_min") || return 1
        freqs=$(_kyroo_frequency_list "$clock_steps") || return 1
        if [ "$requested" != 0 ]; then
            case " $freqs " in *" $requested "*) ;; *) return 1 ;; esac
            [ "$requested" -ge "$minimum" ] || return 1
            if [ "$requested" -lt "$baseline" ]; then target=$requested; fi
        else
            target=$(_kyroo_select_frequency "$freqs" "$baseline" "$percent" "$minimum") || target=$baseline
        fi
    fi
    if [ "$target" != "$current" ]; then
        [ "$(_kyroo_read_uint "$clock_max")" = "$current" ] || return 1
        printf '%s %s %s\n' "$baseline" "$target" "$clock_session" > "$record.new" && mv -f "$record.new" "$record" || return 1
        if ! _kyroo_write_verified "$clock_max" "$target"; then
            if [ "$current" != "$baseline" ]; then printf '%s %s %s\n' "$baseline" "$current" "$clock_session" > "$record"; fi
            return 1
        fi
    fi
    if [ "$target" = "$baseline" ]; then rm -f "$record"; fi
}

_kyroo_cpu_apply() {
    local id result
    result=0
    for id in 0 4 7; do
        _kyroo_clock_apply "$1" "$id" || result=1
    done
    return "$result"
}

_kyroo_gpu_apply() {
    _kyroo_clock_apply "$1" gpu
}

_kyroo_touch_supported() {
    local base
    base=$(_kyroo_perf_path /sys/devices/platform/goodix_ts.0)
    [ -w "$base/switch_report_rate" ] &&
        grep -qx 'DriverVersion:v1.2.2' "$base/driver_info" 2>/dev/null &&
        grep -q 'patch_pid:[[:space:]]*9916R[[:space:]]*$' "$base/chip_info" 2>/dev/null &&
        _kyroo_touch_observed >/dev/null
}

# Goodix returns a blank patch_pid while the controller is suspended on 13T.
# A deferred tick must revalidate the chip before any later write.
_kyroo_touch_suspended() {
    local base
    base=$(_kyroo_perf_path /sys/devices/platform/goodix_ts.0)
    grep -qx 'DriverVersion:v1.2.2' "$base/driver_info" 2>/dev/null &&
        grep -qx 'patch_pid:[[:space:]]*' "$base/chip_info" 2>/dev/null &&
        _kyroo_screen_off
}

_kyroo_touch_observed() {
    local node raw
    node=$(_kyroo_perf_path /sys/devices/platform/goodix_ts.0/switch_report_rate)
    [ -r "$node" ] || return 1
    raw=$(cat "$node") || return 1
    case "$raw" in
        'touch report rate::240HZ') echo 240 ;;
        'touch report rate::480HZ') echo 480 ;;
        *) return 1 ;;
    esac
}

_kyroo_touch_write() {
    local node bit
    node=$(_kyroo_perf_path /sys/devices/platform/goodix_ts.0/switch_report_rate)
    case "$1" in 240) bit=0 ;; 480) bit=1 ;; *) return 1 ;; esac
    printf '%s\n' "$bit" > "$node" && [ "$(_kyroo_touch_observed)" = "$1" ]
}

_kyroo_apply_touch() {
    local original target current
    if [ "$1" = 0 ] && [ ! -e "$STATE/original/touch" ]; then return 0; fi
    _kyroo_touch_supported || return 1
    current=$(_kyroo_touch_observed) || return 1
    if [ "$1" = 1 ]; then
        _kyroo_save_once touch "$current" || return 1
        target=480
    else
        original=$(_kyroo_saved touch) || return 1
        target=$original
    fi
    [ "$current" = "$target" ] || _kyroo_touch_write "$target" || return 1
    if [ "$1" = 0 ]; then rm -f "$STATE/original/touch"; fi
}

_kyroo_valid_config() {
    case "${PROFILE:-balanced}" in stock|battery|balanced|performance|eco|custom) ;; *) return 1 ;; esac
    case "${HZ:-stock}" in stock|60|90|120|144) ;; *) return 1 ;; esac
    case "${TOUCH:-0}" in 0|1) ;; *) return 1 ;; esac
    case "${GUARD:-0}" in 0|1) ;; *) return 1 ;; esac
    return 0
}

perf_caps() {
    local available rates touch touch_label cpu gpu observed
    available=$(_kyroo_available_hz)
    rates=$(_kyroo_refresh_json_array "$available")
    touch=false
    touch_label='Kontrol laju driver tidak terdeteksi'
    if observed=$(_kyroo_touch_observed); then
        touch_label="Goodix ${observed} Hz terbaca. Kunci belum terverifikasi."
    fi
    if _kyroo_touch_supported; then
        touch=true
        touch_label='Goodix 240 / 480 Hz'
    fi
    cpu=false
    _kyroo_cpu_supported && cpu=true
    gpu=false
    _kyroo_gpu_supported && gpu=true
    printf '{"hz":%s,"touch":%s,"touchLabel":"%s","cpu":%s,"gpu":%s,"guard":true}\n' \
        "$rates" "$touch" "$touch_label" "$cpu" "$gpu"
}

perf_apply() {
    local effective available_hz rule_rate needs_touch defer_touch
    defer_touch=0
    needs_touch=${TOUCH:-0}
    case "${RULES:-}" in *:game*|*:both*) needs_touch=1 ;; esac
    _kyroo_valid_config || return 2
    available_hz=
    if [ "${HZ:-stock}" != stock ] || [ -n "${RULES:-}" ]; then
        available_hz=$(_kyroo_available_hz)
        for rule_rate in $(printf '%s' "${RULES:-}" | tr ',' '\n' | awk -F: '$3 != "inherit" {print $3}'); do
            case " $available_hz " in *" $rule_rate "*) ;; *) return 2 ;; esac
        done
    fi
    if [ "${HZ:-stock}" != stock ]; then
        case " $available_hz " in
            *" $HZ "*) ;;
            *) printf 'Hz %s tidak didukung oleh mode layar yang terdeteksi.\n' "$HZ" >&2; return 2 ;;
        esac
    fi
    case "$PROFILE,${RULES:-}" in
        custom,*|*:custom:*) _kyroo_validate_limits || { printf '%s\n' 'Periksa batas CPU dan GPU.' >&2; return 2; } ;;
    esac
    if [ "$needs_touch" = 1 ] && ! _kyroo_touch_supported; then
        if _kyroo_touch_suspended; then
            defer_touch=1
        else
            printf 'TOUCH=1 ditolak: kontrol laju layar sentuh tidak terdeteksi.\n' >&2
            return 3
        fi
    fi
    _kyroo_state_init || return 1

    effective=$PROFILE
    if ! _kyroo_apply_display "$available_hz" ||
       ! _kyroo_cpu_apply "$effective" ||
       ! _kyroo_gpu_apply "$effective" ||
       { [ "$defer_touch" = 0 ] && ! _kyroo_apply_touch "$TOUCH"; }; then
        perf_restore
        return 1
    fi
    return 0
}

perf_restore() {
    local result
    result=0
    _kyroo_display_restore || result=1
    _kyroo_cpu_apply stock || result=1
    _kyroo_gpu_apply stock || result=1
    _kyroo_apply_touch 0 || result=1
    return "$result"
}
