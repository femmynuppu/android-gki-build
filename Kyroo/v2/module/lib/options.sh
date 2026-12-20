#!/system/bin/sh
# shellcheck shell=sh disable=SC3043,SC2154,SC2034
# Hardware and notification settings stay local to this device. Unlike power
# profiles they must never change implicitly when loading another user's slot.
valid_options() {
    [ "$#" = 5 ] || return 1
    case "$1" in 0|7[5-9]|8[0-9]|90) ;; *) return 1 ;; esac
    case "$2" in id|en) ;; *) return 1 ;; esac
    case "$3" in battery|eco) ;; *) return 1 ;; esac
    case "$4" in 0|2|3) ;; *) return 1 ;; esac
    case "$5" in 0|1) ;; *) return 1 ;; esac
}

# The first line stays readable by Alpha 8/9 and stores the boot default.
# The optional second line scopes an independent choice to this kernel boot.
read_options() {
    local extra marker stamp scoped live more file
    CARE=0 LANG_CARE=id SLEEP_PROFILE=battery HEAT=0 SINGLE_PAGE=0
    BOOT_HEAT=0 HEAT_LEVEL=2 HEAT_SESSION='' HEAT_UNCERTAIN=0
    file=$SYSROOT/proc/sys/kernel/random/boot_id
    if [ -r "$file" ]; then
        IFS= read -r HEAT_SESSION < "$file" || HEAT_SESSION=''
        case "$HEAT_SESSION" in
            *[!a-fA-F0-9-]*) HEAT_SESSION='' ;;
            *[a-fA-F0-9]*) ;;
            *) HEAT_SESSION='' ;;
        esac
        [ "${#HEAT_SESSION}" -le 64 ] || HEAT_SESSION=''
    fi
    [ ! -L "$STATE/options" ] || return 1
    [ -e "$STATE/options" ] || return 0
    [ -f "$STATE/options" ] || return 1
    {
        IFS=' ' read -r CARE LANG_CARE SLEEP_PROFILE BOOT_HEAT SINGLE_PAGE extra || return 1
        [ -z "$extra" ] && valid_options "$CARE" "$LANG_CARE" "$SLEEP_PROFILE" "$BOOT_HEAT" "$SINGLE_PAGE" || return 1
        HEAT=$BOOT_HEAT
        if [ "$BOOT_HEAT" != 0 ]; then HEAT_LEVEL=$BOOT_HEAT; fi
        if ! IFS=' ' read -r marker scoped live stamp extra; then
            [ -z "$marker$scoped$live$stamp$extra" ]
            return
        fi
        [ "$marker" = kyro-heat-v1 ] && [ -z "$extra" ] || return 1
        case "$scoped:$live" in 2:0|2:1|3:0|3:1) HEAT_LEVEL=$scoped ;; *) return 1 ;; esac
        [ "$BOOT_HEAT" = 0 ] || [ "$HEAT_LEVEL" = "$BOOT_HEAT" ] || return 1
        case "$stamp" in *[!a-fA-F0-9-]*|'') return 1 ;; esac
        [ "${#stamp}" -le 64 ] || return 1
        if [ "$stamp" != - ]; then
            if [ -z "$HEAT_SESSION" ]; then
                # Do not discard an outstanding session when boot_id is unreadable.
                HEAT_UNCERTAIN=1
                HEAT=$HEAT_LEVEL
            elif [ "$stamp" = "$HEAT_SESSION" ]; then
                if [ "$live" = 1 ]; then HEAT=$HEAT_LEVEL; else HEAT=0; fi
            fi
        fi
        if IFS= read -r more || [ -n "$more" ]; then return 1; fi
    } < "$STATE/options"
    return 0
}

write_options() {
    local now stamp
    now=0 stamp=-
    if [ "$HEAT" != 0 ]; then now=1; fi
    if [ "$HEAT" != "$BOOT_HEAT" ]; then
        [ -n "$HEAT_SESSION" ] || return 1
        stamp=$HEAT_SESSION
    fi
    printf '%s %s %s %s %s\nkyro-heat-v1 %s %s %s\n' \
        "$CARE" "$LANG_CARE" "$SLEEP_PROFILE" "$BOOT_HEAT" "$SINGLE_PAGE" "$HEAT_LEVEL" "$now" "$stamp"
}

heat_fields() {
    local ready=false
    if [ -n "$HEAT_SESSION" ]; then ready=true; fi
    printf '"heat":%s,"bootHeat":%s,"heatLevel":%s,"canSeparate":%s' "$HEAT" "$BOOT_HEAT" "$HEAT_LEVEL" "$ready"
}

# No sysfs, display or profile writes are needed to change a future boot.
set_heat() {
    local before
    [ "$#" = 2 ] || return 2
    before=$HEAT
    case "$1:$2" in
        now:0) HEAT=0 ;;
        now:1) HEAT=$HEAT_LEVEL ;;
        boot:0) BOOT_HEAT=0 ;;
        boot:1) BOOT_HEAT=$HEAT_LEVEL ;;
        level:2|level:3)
            HEAT_LEVEL=$2
            if [ "$HEAT" != 0 ]; then HEAT=$2; fi
            if [ "$BOOT_HEAT" != 0 ]; then BOOT_HEAT=$2; fi ;;
        *) return 2 ;;
    esac
    if [ -z "$HEAT_SESSION" ]; then
        fail "Identitas sesi boot tidak tersedia. Pilihan tidak diubah."
        return 1
    fi
    commit_options "$before" "$SLEEP_PROFILE" "$SINGLE_PAGE" "$CARE" >&2 || return 1
    read_options || return 1
    printf '{%s}\n' "$(heat_fields)"
}

# Single-page swap-in is offered only for an active ZRAM-only swap setup.
zram_only() {
    [ -w "$SYSROOT/proc/sys/vm/page-cluster" ] &&
        awk 'NR==1 {if ($1!="Filename") exit 1;next}
             NF {if ($1 !~ /^\/dev\/(block\/)?zram[0-9]+$/ || $3 !~ /^[1-9][0-9]*$/) exit 1; count++}
             END {if(!count) exit 1}' "$SYSROOT/proc/swaps" 2>/dev/null
}

page_mode() {
    local file record current original owner clock_session
    file=$SYSROOT/proc/sys/vm/page-cluster
    record=$STATE/page-owner
    [ ! -L "$record" ] && [ ! -L "$record.new" ] || return 1
    [ "$1" = 1 ] || [ -f "$record" ] || return 0
    _kyroo_clock_session || return 1
    read -r current < "$file" || return 1
    case "$current" in [0-9]) ;; *) return 1 ;; esac
    if [ -f "$record" ]; then
        read -r original owner < "$record" || return 1
        case "$original" in [1-9]) ;; *) return 1 ;; esac
        if [ "$clock_session" = "$owner" ]; then
            if [ "$current" != 0 ]; then
                # The system replaced our value. Never overwrite it on reset.
                [ "$1" = 0 ] && rm -f "$record" && return 0
                return 1
            fi
            if [ "$1" = 1 ]; then zram_only; return; fi
            printf '%s\n' "$original" > "$file" && [ "$(_kyroo_read_uint "$file")" = "$original" ] &&
                rm -f "$record"
            return
        fi
        rm -f "$record" || return 1
    fi
    [ "$1" = 1 ] || return 0
    zram_only || return 1
    [ "$current" != 0 ] || return 0
    printf '%s %s\n' "$current" "$clock_session" > "$record.new" &&
        mv -f "$record.new" "$record" &&
        [ "$(_kyroo_read_uint "$file")" = "$current" ] &&
        printf '0\n' > "$file" && [ "$(_kyroo_read_uint "$file")" = 0 ]
}

options_json() {
    local ready cluster aidl api route fields
    ready=false aidl=false route=false
    if zram_only; then ready=true; fi
    cluster=$(_kyroo_read_uint "$SYSROOT/proc/sys/vm/page-cluster") || cluster=null
    if [ -z "$SYSROOT" ]; then
        api=$(getprop ro.build.version.sdk)
        if _kyroo_uint "$api" && [ "$api" -ge 34 ] &&
            timeout 1 service check android.hardware.power.IPower/default 2>/dev/null | grep -q ': found$'; then aidl=true; fi
        if [ -x /system/bin/taskset ] && [ -d /sys/devices/system/cpu/cpufreq/policy7 ]; then route=true; fi
    fi
    fields=$(heat_fields) || return 1
    printf '{"care":%s,"language":"%s","sleepProfile":"%s","singlePage":%s,"pageCluster":%s,"zramOnly":%s,"powerAidl":%s,"route":%s,%s}' \
        "$CARE" "$LANG_CARE" "$SLEEP_PROFILE" "$SINGLE_PAGE" "$cluster" "$ready" "$aidl" "$route" "$fields"
}

# A notification is deliberately separate from the charger driver. A vendor's
# charge_control_limit can be a cooling level, not an end-of-charge percentage.
care_tick() {
    local battery level status flag message outcome
    [ "${CARE:-0}" != 0 ] || return 0
    battery=$SYSROOT/sys/class/power_supply/battery
    flag=$STATE/care-alert
    [ ! -L "$flag" ] || return 1
    read -r status < "$battery/status" || return 0
    case "$status" in
        Charging|Full) ;;
        Discharging) rm -f "$flag"; return ;;
        *) return 0 ;;
    esac
    [ ! -f "$flag" ] || return 0
    level=$(_kyroo_read_uint "$battery/capacity") || return 0
    [ "$level" -ge "$CARE" ] && [ "$level" -le 100 ] || return 0
    message="Baterai sudah $level%. Target $CARE% tercapai. Kamu bisa mencabut pengisi daya."
    if [ "$LANG_CARE" = en ]; then message="Battery at $level%. Your $CARE% target has been reached. You can unplug now."; fi
    outcome=failed
    if timeout 3 cmd notification post -t KYRO kyroo-battery "$message" >/dev/null 2>&1; then outcome=sent; fi
    printf '%s\n' "$outcome" > "$flag"
}

extras_reset() {
    page_mode 0 || return 1
    if [ -f "$STATE/render" ]; then render_sync "" || return 1; fi
    rm -f "$STATE/options" "$STATE/options.new" "$STATE/care-alert" "$STATE/routing" || return 1
    read_options
}

set_options() {
    local old_care old_page old_heat old_sleep
    [ "$#" = 5 ] || return 2
    # New clients use "keep" for unrelated controls. Legacy callers passing
    # an explicit new severity keep the original persistent behavior.
    if [ "$4" = keep ]; then set -- "$1" "$2" "$3" "$HEAT" "$5"; fi
    valid_options "$@" || return 2
    old_care=$CARE old_page=$SINGLE_PAGE old_heat=$HEAT old_sleep=$SLEEP_PROFILE
    CARE=$1 LANG_CARE=$2 SLEEP_PROFILE=$3 HEAT=$4 SINGLE_PAGE=$5
    if [ "$HEAT" != "$old_heat" ]; then
        BOOT_HEAT=$HEAT
        if [ "$HEAT" != 0 ]; then HEAT_LEVEL=$HEAT; fi
    fi
    commit_options "$old_heat" "$old_sleep" "$old_page" "$old_care"
}

commit_options() {
    local old_heat old_sleep old_page old_care refresh tmp new_page
    old_heat=$1 old_sleep=$2 old_page=$3 old_care=$4
    [ "$HEAT_UNCERTAIN" = 0 ] || return 1
    new_page=$SINGLE_PAGE
    tmp=$STATE/options.new
    [ ! -L "$STATE/options" ] && [ ! -L "$tmp" ] || return 1
    [ ! -e "$tmp" ] || [ -f "$tmp" ] || return 1
    rm -f "$tmp" || return 1
    (umask 077; write_options > "$tmp") || { rm -f "$tmp"; return 1; }
    refresh=0
    if [ "$old_heat" != "$HEAT" ] || [ "$old_sleep" != "$SLEEP_PROFILE" ]; then refresh=1; fi
    if [ "$old_page" != "$SINGLE_PAGE" ] && ! page_mode "$SINGLE_PAGE"; then
        page_mode "$old_page" || : > "$STATE/problem"
        rm -f "$tmp"
        fail 'Setelan swap tidak bisa diverifikasi.'
        return 1
    fi
    if { [ "$refresh" = 1 ] && ! perf_tick event; } ||
        ! mv -f "$tmp" "$STATE/options"; then
        rm -f "$tmp"
        if read_options; then
            if [ "$old_page" != "$new_page" ]; then page_mode "$old_page" || : > "$STATE/problem"; fi
            if [ "$refresh" = 1 ]; then perf_tick event || : > "$STATE/problem"; fi
        else
            : > "$STATE/problem"
        fi
        return 1
    fi
    if [ "$old_care" != "$CARE" ]; then rm -f "$STATE/care-alert"; fi
    if [ "$refresh" = 1 ] || [ "$old_care" != "$CARE" ]; then
        start_monitor || { : > "$STATE/problem"; return 1; }
    fi
    return 0
}

# Only modes advertised by Android are selectable. Do not edit device_config
# or overwrite user-defined FPS/downscaling interventions.
game_modes() {
    local result current available
    [ "$#" = 1 ] && valid_apps "$1" || return 2
    case "$1" in -|*,*) return 2 ;; esac
    [ "$(timeout 2 cmd activity get-current-user)" = 0 ] || return 1
    result=$(timeout 2 cmd game list-modes "$1") || return 1
    case "$result" in
        "$1 current mode: "*" available game modes: ["*"]") ;;
        *) return 1 ;;
    esac
    current=${result#*current mode: }
    current=${current%%,*}
    available=${result#*\[}
    available=$(printf '%s' "${available%\]}" | tr -d ' ')
    case "$current" in unsupported|standard|performance|battery|custom) ;; *) return 1 ;; esac
    case "$available" in *[!a-z,]*) return 1 ;; esac
    printf '{"current":"%s","available":"%s"}\n' "$current" "$available"
}

game_set() {
    local available result
    [ "$#" = 2 ] || return 2
    case "$2" in standard|performance|battery|custom) ;; *) return 2 ;; esac
    result=$(game_modes "$1") || return 1
    case "$result" in *'"current":"unsupported"'*) return 1 ;; esac
    available=${result#*'"available":"'}
    available=${available%%\"*}
    case ",$available," in *,"$2",*) ;; *) return 1 ;; esac
    timeout 3 cmd game mode --user 0 "$2" "$1" >/dev/null || return 1
    result=$(game_modes "$1") || return 1
    case "$result" in *"\"current\":\"$2\""*) printf '%s\n' "$result" ;; *) return 1 ;; esac
}
