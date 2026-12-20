#!/system/bin/sh
# shellcheck shell=sh disable=SC2154,SC2034,SC3043
# All state-changing entry points run under the same advisory lock.
conflicts() {
    found=''
    for id in HOS3_13T_Tweaks femii-kernel-optimizer perfmtk thermal_engine_disabler_only; do
        path=$MODULES/$id
        if [ -d "$path" ] && [ ! -e "$path/disable" ]; then
            found="${found:+$found,}$id"
        fi
    done
    printf '%s' "$found"
}

thermal_disabled() {
    any=0
    for file in "$SYSROOT"/sys/class/thermal/thermal_zone*/mode; do
        [ -r "$file" ] || continue
        read -r mode < "$file" || continue
        case "$mode" in enabled) return 1 ;; disabled) any=1 ;; esac
    done
    [ "$any" = 1 ]
}

blocked() {
    [ -e "$MODDIR/disable" ] || [ -e "$MODDIR/remove" ] || [ -n "$(conflicts)" ] || [ -f "$STATE/conflict" ] || thermal_disabled
}

fail() { printf '%s\n' "$*" >&2; return 1; }

status() {
    perf=$(perf_caps) && mem=$(ALGO=auto memory_caps) || return 1
    [ -n "$perf" ] && [ -n "$mem" ] || return 1
    options=null
    if command -v options_json >/dev/null 2>&1; then options=$(options_json) || return 1; fi
    conflicts_now=$(conflicts)
    readonly_mode=false
    if blocked; then readonly_mode=true; fi
    thermal=false
    if thermal_disabled; then thermal=true; fi
    problem=false
    if [ -f "$STATE/problem" ] || [ -f "$STATE/config.new" ]; then problem=true; fi
    last=null
    if [ -s "$STATE/previous" ]; then last=$(read_config "$STATE/previous" && config_json) || last=null; fi
    printf '{"previous":%s,"config":%s,"perf":%s,"mem":%s,"options":%s,"conflicts":"%s","blocked":%s,"problem":%s,"thermalDisabled":%s}\n' \
        "$last" "$(config_json)" "$perf" "$mem" "$options" "$conflicts_now" "$readonly_mode" "$problem" "$thermal"
}

apply_tcp() {
    if [ "$BBR" = 0 ]; then tcp_restore
    elif _kyroo_tcp_supported bbr; then tcp_apply
    else return 0
    fi
}

run_profile() {
    perf_apply && apply_tcp || return 1
    rm -f "$STATE/effective" "$STATE/reason"
    if needs_monitor; then
        perf_tick
    else
        _kyroo_monitor_write_state effective "$PROFILE:$HZ" &&
            _kyroo_monitor_write_state reason none
    fi
}

rollback_profile() {
    read_config && run_profile && return 0
    : > "$STATE/problem"
    fail "Pemulihan profil belum lengkap. Periksa setelan dan pulihkan nilai awal."
}

commit_config() {
    mv -f "$STATE/config.new" "$STATE/config" || {
        fail "Gagal menyimpan konfigurasi. Periksa status perangkat sebelum mencoba lagi."
        return 1
    }
}

apply_settings() {
    valid_perf "$@" && [ "$5:$6:$8" = "0:0:-" ] || { fail "Opsi profil tidak valid."; return 1; }
    write_config > "$STATE/previous.new" || return 1
    set_perf "$@"
    stage_config || return 1
    if ! run_profile || ! commit_config; then
        rollback_profile
        rm -f "$STATE/config.new"
        return 1
    fi
    mv -f "$STATE/previous.new" "$STATE/previous" || return 1
    backup_config=$(read_config "$STATE/previous" && write_config) || backup_config=
    [ -z "$backup_config" ] || _kyroo_auto_profile_backup_config "$backup_config" || :
    start_monitor
}

# Toggle exactly one feature in the saved config. Avoid replaying the display
# policy, scanning capabilities and reapplying unrelated clocks on each tap.
toggle_feature() {
    [ "$#" = 2 ] || return 2
    case "$2" in 0|1) ;; *) return 2 ;; esac
    prior=$(config_json) || return 1
    case "$1" in
        touch) TOUCH=$2 ;;
        guard) GUARD=$2 ;;
        bbr) BBR=$2 ;;
        sleep) SLEEP_MODE=$2 ;;
        *) return 2 ;;
    esac
    (read_config && write_config) > "$STATE/previous.new" || return 1
    stage_config || return 1
    if ! apply_feature "$1" >&2 || ! commit_config; then
        if ! read_config || ! apply_feature "$1" >&2; then : > "$STATE/problem"; fi
        rm -f "$STATE/config.new" "$STATE/previous.new"
        fail "Setelan gagal diterapkan. Periksa status perangkat."
        return 1
    fi
    mv -f "$STATE/previous.new" "$STATE/previous" || return 1
    backup_config=$(read_config "$STATE/previous" && write_config) || backup_config=
    [ -z "$backup_config" ] || _kyroo_auto_profile_backup_config "$backup_config" || :
    start_monitor || return 1
    tcp=$(_kyroo_read "$(_kyroo_path 'proc/sys/net/ipv4/tcp_congestion_control')") || tcp=
    _kyroo_valid_token "$tcp" || tcp=
    printf '{"config":%s,"previous":%s,"tcp":"%s"}\n' "$(config_json)" "$prior" "$tcp"
}

apply_feature() {
    case "$1" in
        bbr) apply_tcp ;;
        touch)
            case "${HEAT:-0}:${SLEEP_MODE:-0}:$RULES" in
                [23]:*|*:1:*|*:game*|*:both*) perf_tick event ;;
                *) _kyroo_apply_touch "$TOUCH" ;;
            esac ;;
        guard)
            if [ "$GUARD" = 1 ]; then
                _kyroo_monitor_write_state pressure "$(_kyroo_monitor_pressure)"
            else
                _kyroo_monitor_write_state pressure unknown
            fi ;;
        sleep) perf_tick event ;;
    esac
}

apply_memory() {
    valid_memory "$@" || { fail "Ukuran atau algoritma tidak valid."; return 1; }
    SIZE=$1 ALGO=$2 MANAGED=1
    stage_config || return 1
    if ! memory_apply; then
        rm -f "$STATE/config.new"
        return 1
    fi
    commit_config
}

reset_config() {
    reset_backup=''
    if read_config; then reset_backup=$(write_config); fi
    set_perf stock stock 0 0 0 0 0 -
    SIZE=8 ALGO=auto MANAGED=0
    stage_config && commit_config || return 1
    failed=0
    if perf_restore; then
        rm -f "$STATE"/original/cpu_policy*_max "$STATE"/original/gpu_*_max \
            "$STATE/original/display_peak_refresh_rate" "$STATE/original/display_min_refresh_rate" \
            "$STATE/original/display_miui_refresh_rate"
    else
        failed=1
    fi
    tcp_restore || failed=1
    memory_restore || failed=1
    if command -v extras_reset >/dev/null 2>&1; then extras_reset || failed=1; fi
    if [ "$failed" = 1 ]; then
        : > "$STATE/problem"
        fail "Pemulihan sebagian. KYRO tidak akan menerapkan ulang profil. Swap aktif dibiarkan hingga reboot."
        return 1
    fi
    [ -z "$reset_backup" ] || _kyroo_auto_profile_backup_config "$reset_backup" || :
    rm -f "$STATE/display_pending" "$STATE/problem" "$STATE/reason" "$STATE/pressure" "$STATE/effective" "$STATE/previous" "$STATE/previous.new"
}

boot_config() {
    if [ -n "$(conflicts)" ] || thermal_disabled; then
        : > "$STATE/conflict"
        return 0
    fi
    rm -f "$STATE/conflict"
    blocked && return 1
    run_profile || { : > "$STATE/problem"; return 1; }
    start_monitor || { : > "$STATE/problem"; return 1; }
    if [ "$MANAGED" = 1 ]; then memory_apply || { : > "$STATE/problem"; return 1; }; fi
    rm -f "$STATE/problem"
}

# Each slot is one private file. Read saved values as data, never as commands.
profile_list() {
    sep=''
    printf '['
    for slot in 1 2 3 4 5 6 7 8 9 10; do
        file=$STATE/profile.$slot
        [ -f "$file" ] && [ ! -L "$file" ] || continue
        stamp=$(sed -n '2p' "$file")
        _kyroo_uint "$stamp" && [ "${#stamp}" = 10 ] || continue
        saved=$(read_config "$file" && config_json) || continue
        printf '%s{"slot":%s,"time":%s,"config":%s}' "$sep" "$slot" "$stamp" "$saved"
        sep=,
    done
    printf ']\n'
}

_kyroo_profile_next_stamp() {
    local profile_now profile_max profile_stamp profile_file profile_clock profile_clock_tmp
    profile_now=$(date +%s) || return 1
    _kyroo_uint "$profile_now" && [ "${#profile_now}" = 10 ] || return 1
    profile_max=0
    profile_clock=$STATE/profile.clock
    profile_clock_tmp=$profile_clock.new
    [ ! -L "$profile_clock" ] && [ ! -L "$profile_clock_tmp" ] || return 1
    [ ! -e "$profile_clock" ] || [ -f "$profile_clock" ] || return 1
    [ ! -e "$profile_clock_tmp" ] || [ -f "$profile_clock_tmp" ] || return 1
    if [ -f "$profile_clock" ]; then
        read -r profile_stamp < "$profile_clock" || return 1
        _kyroo_uint "$profile_stamp" && [ "${#profile_stamp}" = 10 ] || return 1
        if [ "$profile_stamp" -ge "$profile_max" ]; then profile_max=$profile_stamp; fi
    else
        # Scan legacy slots just once when migrating the saved profiles.
        for profile_file in "$STATE"/profile.[1-9] "$STATE/profile.10"; do
            [ -f "$profile_file" ] && [ ! -L "$profile_file" ] || continue
            profile_stamp=$(sed -n '2p' "$profile_file") || profile_stamp=
            if _kyroo_uint "$profile_stamp" && [ "${#profile_stamp}" = 10 ] && [ "$profile_stamp" -gt "$profile_max" ]; then
                profile_max=$profile_stamp
            fi
        done
    fi
    if [ "$profile_max" -ge "$profile_now" ]; then
        [ "$profile_max" != 9999999999 ] || return 1
        profile_stamp=$((profile_max + 1))
    else
        profile_stamp=$profile_now
    fi
    [ "${#profile_stamp}" = 10 ] || return 1
    if [ -e "$profile_clock_tmp" ]; then rm -f "$profile_clock_tmp" || return 1; fi
    (umask 077; printf '%s\n' "$profile_stamp" > "$profile_clock_tmp") || return 1
    mv -f "$profile_clock_tmp" "$profile_clock" || { rm -f "$profile_clock_tmp"; return 1; }
    chmod 0600 "$profile_clock" || return 1
    printf '%s\n' "$profile_stamp"
}

_kyroo_profile_store() {
    local profile_slot profile_config profile_file profile_tmp profile_stamp
    profile_slot=$1
    profile_config=$2
    case "$profile_slot" in 1|2|3|4|5|6|7|8|9|10) ;; *) return 1 ;; esac
    case "$profile_config" in
        *'
'*) return 1 ;;
    esac
    profile_file=$STATE/profile.$profile_slot
    profile_tmp=$profile_file.new
    [ ! -L "$profile_file" ] && [ ! -L "$profile_tmp" ] || return 1
    [ ! -e "$profile_file" ] || [ -f "$profile_file" ] || return 1
    if [ -e "$profile_tmp" ]; then
        [ -f "$profile_tmp" ] && [ ! -L "$profile_tmp" ] || return 1
        rm -f "$profile_tmp" || return 1
    fi
    profile_stamp=$(_kyroo_profile_next_stamp) || return 1
    (umask 077; printf '%s\n%s\n' "$profile_config" "$profile_stamp" > "$profile_tmp") || return 1
    [ ! -L "$profile_file" ] || { rm -f "$profile_tmp"; return 1; }
    mv -f "$profile_tmp" "$profile_file" || { rm -f "$profile_tmp"; return 1; }
    chmod 0600 "$profile_file" || return 1
    [ -f "$profile_file" ] && [ ! -L "$profile_file" ]
}

_kyroo_auto_profile_backup_config() {
    local backup_config backup_slot backup_oldest backup_stamp backup_file backup_tmp backup_slot_candidate
    backup_config=$1
    backup_slot=''
    backup_oldest=''
    for backup_slot_candidate in 6 7 8 9 10; do
        backup_file=$STATE/profile.$backup_slot_candidate
        [ ! -L "$backup_file" ] || continue
        backup_tmp=$backup_file.new
        [ ! -L "$backup_tmp" ] || continue
        [ ! -e "$backup_tmp" ] || [ -f "$backup_tmp" ] || continue
        if [ ! -e "$backup_file" ]; then backup_slot=$backup_slot_candidate; break; fi
        [ -f "$backup_file" ] || continue
        backup_stamp=$(sed -n '2p' "$backup_file") || backup_stamp=
        if ! _kyroo_uint "$backup_stamp" || [ "${#backup_stamp}" != 10 ]; then
            backup_slot=$backup_slot_candidate
            break
        fi
        if [ -z "$backup_oldest" ] || [ "$backup_stamp" -lt "$backup_oldest" ]; then
            backup_slot=$backup_slot_candidate
            backup_oldest=$backup_stamp
        fi
    done
    [ -n "$backup_slot" ] || return 1
    _kyroo_profile_store "$backup_slot" "$backup_config"
}

save_profile() {
    profile_config=$(write_config) || return 1
    _kyroo_profile_store "$1" "$profile_config" || return 1
    profile_list
}

delete_profile() {
    local profile_file profile_stamp
    profile_file=$STATE/profile.$1
    [ -f "$profile_file" ] && [ ! -L "$profile_file" ] || { fail "Profil sudah tidak tersedia."; return 1; }
    profile_stamp=$(sed -n '2p' "$profile_file") || profile_stamp=
    _kyroo_uint "$profile_stamp" && [ "${#profile_stamp}" = 10 ] && [ "$profile_stamp" = "$2" ] || {
        fail "Profil sudah berubah. Muat ulang daftar profil."; return 1;
    }
    rm -f "$profile_file" || { fail "Profil gagal dihapus."; return 1; }
    [ ! -e "$profile_file" ] || return 1
    profile_list
}

restore_profile() {
    file=$STATE/profile.$1
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    [ "$(sed -n '2p' "$file")" = "$2" ] || return 1
    read_config "$file" || return 1
    set -- "$PROFILE" "$HZ" "$TOUCH" "$GUARD" 0 0 "$BBR" - "${RULES:--}" "$SLEEP_MODE" "$LIMITS"
    # Restore performance only. Keep the current ZRAM configuration and undo history.
    read_config && apply_settings "$@"
}

dispatch() {
    command_name=${1:-}
    [ "$#" -gt 0 ] && shift
    case "$command_name" in
        apply|memory|toggle) ;;
        save|restore|delete)
            case "$command_name:${1:-}" in
                save:[1-5]|restore:[1-9]|restore:10|delete:[1-9]|delete:10) ;;
                *) return 2 ;;
            esac
            if [ "$command_name" = save ]; then [ "$#" = 1 ] || return 2
            else [ "$#" = 2 ] && _kyroo_uint "$2" && [ "${#2}" = 10 ] || return 2
            fi ;;
        clocks|profiles|status|boot|reset|uninstall|tick) [ "$#" -eq 0 ] || return 2 ;;
        *) return 2 ;;
    esac
    if [ "$command_name" = uninstall ]; then
        if [ -f "$STATE/conflict" ] && [ ! -e "$STATE/config" ]; then
            rm -f "$STATE/conflict"
            return 0
        fi
        reset_config >&2 || return 1
        rm -f "$STATE/config" "$STATE/conflict" "$STATE"/profile.[1-5] "$STATE"/profile.[1-5].new "$STATE"/profile.[6-9] "$STATE"/profile.[6-9].new "$STATE/profile.10" "$STATE/profile.10.new" "$STATE/profile.clock" "$STATE/profile.clock.new"
        return 0
    fi
    if [ "$command_name" != reset ]; then
        read_config || { fail "Konfigurasi tidak valid. Gunakan pemulihan."; return 1; }
    fi
    case "$command_name" in
        clocks) clock_tables; return ;;
        profiles) profile_list; return ;;
        status) status; return ;;
        boot) boot_config >&2; return ;;
    esac
    blocked && { fail "Ada modul aktif lain atau KYRO dinonaktifkan. Periksa di KernelSU lalu reboot."; return 1; }
    case "$command_name" in
        tick)
            needs_monitor || return 3
            perf_tick >&2
            return ;;
        save) save_profile "$1"; return ;;
        restore) restore_profile "$@" >&2 || return 1 ;;
        delete) delete_profile "$@"; return ;;
        toggle) toggle_feature "$@"; return ;;
        apply) apply_settings "$@" >&2 || return 1 ;;
        memory) apply_memory "$@" >&2 || return 1 ;;
        reset) reset_config >&2 || return 1 ;;
    esac
    status
}
