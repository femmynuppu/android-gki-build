#!/system/bin/sh
# KernelSU runs this library in BusyBox ash, which supports local variables.
# shellcheck disable=SC3043
# KYRO v2 memory and TCP controls. This file is intended to be sourced.
# All paths except STATE/MODDIR are rooted at SYSROOT to support offline tests.

_kyroo_mem_err() {
    printf 'KYRO: %s\n' "$1" >&2
}

_kyroo_path() {
    case "${SYSROOT:-/}" in
        ''|/) printf '/%s\n' "${1#/}" ;;
        *) printf '%s/%s\n' "${SYSROOT%/}" "${1#/}" ;;
    esac
}

_kyroo_read() {
    local value
    [ -r "$1" ] || return 1
    IFS= read -r value < "$1" || :
    printf '%s' "$value"
}

_kyroo_has_line() {
    local line
    [ -r "$1" ] || return 1
    while IFS= read -r line; do
        [ "$line" = "$2" ] && return 0
    done < "$1"
    return 1
}

_kyroo_write() {
    [ -e "$2" ] || return 1
    printf '%s\n' "$1" > "$2" 2>/dev/null
}

_kyroo_valid_token() {
    case "$1" in
        ''|*[!a-zA-Z0-9_-]*) return 1 ;;
        *) return 0 ;;
    esac
}

_kyroo_valid_size() {
    case "$1" in
        4|6|8|12|24) return 0 ;;
        *) return 1 ;;
    esac
}

_kyroo_size_bytes() {
    case "$1" in
        4) printf '4294967296\n' ;;
        6) printf '6442450944\n' ;;
        8) printf '8589934592\n' ;;
        12) printf '12884901888\n' ;;
        24) printf '25769803776\n' ;;
        *) return 1 ;;
    esac
}

_kyroo_zram_dir() { _kyroo_path 'sys/block/zram0'; }
_kyroo_zram_dev() { _kyroo_path 'dev/block/zram0'; }

_kyroo_zram_ready() {
    local dir dev number identity major_hex minor_hex major minor
    dir=$(_kyroo_zram_dir)
    dev=$(_kyroo_zram_dev)
    [ -d "$dir" ] && [ -e "$dev" ] || return 1
    [ -n "${SYSROOT:-}" ] || [ -b "$dev" ] || return 1
    number=$(_kyroo_read "$dir/dev") || return 1
    case "$number" in
        *[!0-9:]*|:*|*:) return 1 ;;
        *:*) ;;
        *) return 1 ;;
    esac
    _kyroo_has_line "$dir/uevent" 'DEVNAME=zram0' || return 1
    identity=$(stat -L -c '%t:%T' "$dev" 2>/dev/null) || return 1
    case "$identity" in
        *:*) major_hex=${identity%%:*}; minor_hex=${identity#*:} ;;
        *) return 1 ;;
    esac
    case "$major_hex$minor_hex" in ''|*[!0-9a-fA-F]*) return 1 ;; esac
    major=$((0x$major_hex)) 2>/dev/null || return 1
    minor=$((0x$minor_hex)) 2>/dev/null || return 1
    [ "$number" = "$major:$minor" ] || return 1
    [ -r "$dir/comp_algorithm" ] && [ -r "$dir/disksize" ] && [ -e "$dir/reset" ]
}

_kyroo_comp_tokens() (
    # A bracketed compressor such as [zstd] must never expand to a pathname.
    set -f
    local dir raw token cleaned
    dir=$(_kyroo_zram_dir)
    raw=$(_kyroo_read "$dir/comp_algorithm") || return 1
    for token in $raw; do
        cleaned=${token#\[}
        cleaned=${cleaned%\]}
        _kyroo_valid_token "$cleaned" || continue
        printf '%s\n' "$cleaned"
    done
)

_kyroo_comp_supported() {
    local wanted item
    wanted=$1
    for item in $(_kyroo_comp_tokens); do
        [ "$item" = "$wanted" ] && return 0
    done
    return 1
}

_kyroo_comp_selected() (
    # A bracketed compressor such as [zstd] must never expand to a pathname.
    set -f
    local dir raw token cleaned selected count only
    dir=$(_kyroo_zram_dir)
    raw=$(_kyroo_read "$dir/comp_algorithm") || return 1
    selected=
    count=0
    only=
    for token in $raw; do
        count=$((count + 1))
        cleaned=${token#\[}
        cleaned=${cleaned%\]}
        case "$token" in
            \[*\]) selected=$cleaned ;;
        esac
        only=$cleaned
    done
    # A single plain token is accepted for regular-file sysfs fixtures.
    [ -n "$selected" ] || { [ "$count" -eq 1 ] 2>/dev/null && selected=$only; }
    _kyroo_valid_token "$selected" || return 1
    printf '%s\n' "$selected"
)

_kyroo_choose_algorithm() {
    local requested current item
    requested=${ALGO:-auto}
    [ -n "$requested" ] || requested=auto
    if [ "$requested" != auto ]; then
        _kyroo_valid_token "$requested" || return 1
        _kyroo_comp_supported "$requested" || return 1
        printf '%s\n' "$requested"
        return 0
    fi
    if _kyroo_comp_supported lz4k; then
        printf 'lz4k\n'
        return 0
    fi
    current=$(_kyroo_comp_selected 2>/dev/null) || current=
    if [ -n "$current" ] && _kyroo_comp_supported "$current"; then
        printf '%s\n' "$current"
        return 0
    fi
    if _kyroo_comp_supported lz4; then
        printf 'lz4\n'
        return 0
    fi
    for item in $(_kyroo_comp_tokens); do
        printf '%s\n' "$item"
        return 0
    done
    return 1
}

_kyroo_swap_state() {
    local swaps dev filename used count target target_size kind size priority
    swaps=$(_kyroo_path 'proc/swaps')
    dev=$(_kyroo_zram_dev)
    [ -r "$swaps" ] || return 1
    count=0
    target=0
    target_size=0
    {
    read -r filename kind size used priority || return 1
    [ "$filename $kind $size $used $priority" = "Filename Type Size Used Priority" ] || return 1
    while read -r filename kind size used priority; do
        [ -n "$filename" ] || continue
        case "$size:$used" in *[!0-9:]*|:*|*:) return 1 ;; esac
        [ "$size" -gt 0 ] && [ "$used" -le "$size" ] || return 1
        count=$((count + 1))
        if _kyroo_swap_path_matches "$filename" "$dev"; then
            target=1
            target_size=$size
        fi
    done
    } < "$swaps"
    printf '%s %s %s\n' "$count" "$target" "$target_size"
}

_kyroo_swap_path_matches() {
    local path dev mapped_path path_id dev_id
    path=$1
    dev=$2
    [ "$path" = "$dev" ] && return 0
    case "$path" in */zram0) ;; *) return 1 ;; esac
    mapped_path=$(_kyroo_path "$path")
    [ -e "$mapped_path" ] || return 1
    path_id=$(stat -L -c '%t:%T' "$mapped_path" 2>/dev/null) || return 1
    dev_id=$(stat -L -c '%t:%T' "$dev" 2>/dev/null) || return 1
    [ -n "$path_id" ] && [ "$path_id" = "$dev_id" ]
}

_kyroo_parse_swap_state() {
    local count target kib
    IFS=' ' read -r count target kib <<EOF
$1
EOF
    _KYROO_SWAP_COUNT=$count
    _KYROO_SWAP_TARGET=$target
    _KYROO_SWAP_KIB=$kib
}

_kyroo_mount_check() {
    local mounts dev source target rest
    mounts=$(_kyroo_path 'proc/mounts')
    dev=$(_kyroo_zram_dev)
    [ -r "$mounts" ] || return 1
    while read -r source target rest; do
        [ -n "$source" ] || continue
        case "$source" in
            "$dev"|*/zram0) return 1 ;;
        esac
    done < "$mounts"
    return 0
}

_kyroo_state_dir() {
    [ -n "${STATE:-}" ] || return 1
    printf '%s\n' "${STATE%/}"
}

_kyroo_save_mem_state() {
    local state file temp old_size old_algo
    state=$(_kyroo_state_dir) || return 1
    mkdir -p "$state" 2>/dev/null || return 1
    file="$state/memory.state"
    if [ -e "$file" ]; then
        _kyroo_load_mem_state || return 1
        return 0
    fi
    old_size=$1
    old_algo=$2
    case "$old_size" in
        ''|*[!0-9]*) return 1 ;;
    esac
    _kyroo_valid_token "$old_algo" || return 1
    temp="$state/.memory.state.$$"
    (umask 077; printf 'disksize=%s\nalgorithm=%s\n' "$old_size" "$old_algo" > "$temp") || return 1
    mv "$temp" "$file" 2>/dev/null || { rm -f "$temp"; return 1; }
}

_kyroo_load_mem_state() {
    local state file key value
    state=$(_kyroo_state_dir) || return 1
    file="$state/memory.state"
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    _KYROO_OLD_DISKSIZE=
    _KYROO_OLD_ALGORITHM=
    while IFS='=' read -r key value; do
        case "$key" in
            disksize) _KYROO_OLD_DISKSIZE=$value ;;
            algorithm) _KYROO_OLD_ALGORITHM=$value ;;
        esac
    done < "$file"
    case "$_KYROO_OLD_DISKSIZE" in ''|*[!0-9]*) return 1 ;; esac
    _kyroo_valid_token "$_KYROO_OLD_ALGORITHM" || return 1
    return 0
}

_kyroo_save_tcp_state() {
    local state file temp old_cc
    state=$(_kyroo_state_dir) || return 1
    mkdir -p "$state" 2>/dev/null || return 1
    file="$state/tcp.state"
    if [ -e "$file" ]; then
        _kyroo_load_tcp_state || return 1
        return 0
    fi
    old_cc=$1
    _kyroo_valid_token "$old_cc" || return 1
    temp="$state/.tcp.state.$$"
    (umask 077; printf 'congestion=%s\n' "$old_cc" > "$temp") || return 1
    mv "$temp" "$file" 2>/dev/null || { rm -f "$temp"; return 1; }
}

_kyroo_load_tcp_state() {
    local state file key value
    state=$(_kyroo_state_dir) || return 1
    file="$state/tcp.state"
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    _KYROO_OLD_CC=
    while IFS='=' read -r key value; do
        [ "$key" = congestion ] && _KYROO_OLD_CC=$value
    done < "$file"
    _kyroo_valid_token "$_KYROO_OLD_CC" || return 1
    return 0
}

_kyroo_tcp_available() {
    local path raw token
    path=$(_kyroo_path 'proc/sys/net/ipv4/tcp_available_congestion_control')
    raw=$(_kyroo_read "$path") || return 1
    for token in $raw; do
        _kyroo_valid_token "$token" || continue
        printf '%s\n' "$token"
    done
}

_kyroo_tcp_supported() {
    local wanted item
    wanted=$1
    for item in $(_kyroo_tcp_available); do
        [ "$item" = "$wanted" ] && return 0
    done
    return 1
}

_kyroo_tool_spec() {
    local name path busybox
    name=$1
    _KYROO_TOOL_BIN=
    _KYROO_TOOL_APPLET=
    path=$(command -v "$name" 2>/dev/null) || path=
    if [ -n "$path" ] && [ -x "$path" ]; then
        _KYROO_TOOL_BIN=$path
        _KYROO_TOOL_APPLET=
        return 0
    fi
    for busybox in "${BB:-}" /data/adb/ksu/bin/busybox; do
        [ -n "$busybox" ] && [ -x "$busybox" ] || continue
        _KYROO_TOOL_BIN=$busybox
        _KYROO_TOOL_APPLET=$name
        return 0
    done
    return 1
}

_kyroo_run_tool_setup() {
    local name
    name=$1
    shift
    _kyroo_tool_spec "$name" || return 1
    if [ -n "$_KYROO_TOOL_APPLET" ]; then
        _kyroo_run_setup "$_KYROO_TOOL_BIN" "$_KYROO_TOOL_APPLET" "$@"
    else
        _kyroo_run_setup "$_KYROO_TOOL_BIN" "$@"
    fi
}

_kyroo_little_cpus() {
    local base policy minimum maximum cpus selected normalized mode
    if [ -n "${LITTLE_CPUS:-}" ]; then
        case "$LITTLE_CPUS" in *[!0-9,-]*) return 0 ;; esac
        normalized=$LITTLE_CPUS
    else
        normalized=
    fi
    if [ -z "$normalized" ]; then
        base=$(_kyroo_path 'sys/devices/system/cpu/cpufreq')
        minimum=
        selected=
        for policy in "$base"/policy*; do
            [ -d "$policy" ] || continue
            maximum=$(_kyroo_read "$policy/cpuinfo_max_freq") || continue
            case "$maximum" in ''|*[!0-9]*) continue ;; esac
            cpus=$(_kyroo_read "$policy/related_cpus") || cpus=
            [ -n "$cpus" ] || cpus=$(_kyroo_read "$policy/affected_cpus") || cpus=
            case "$cpus" in ''|*[!0-9,\ -]*) continue ;; esac
            if [ -z "$minimum" ] || [ "$maximum" -lt "$minimum" ] 2>/dev/null; then
                minimum=$maximum
                selected=$cpus
            elif [ "$maximum" -eq "$minimum" ] 2>/dev/null; then
                selected="$selected $cpus"
            fi
        done
        normalized=$(printf '%s' "$selected" | tr -s ' ' ',')
        normalized=${normalized%,}
    fi
    case "$normalized" in *[!0-9,-]*|'') return 0 ;; esac
    mode=$(_kyroo_taskset_mode "$normalized") || return 0
    [ -n "$mode" ] || return 0
    printf '%s\n' "$normalized"
}

_kyroo_cpu_mask() {
    local cpulist part first last cpu mask hex
    cpulist=$1
    mask=0
    while [ -n "$cpulist" ]; do
        case "$cpulist" in
            *,*) part=${cpulist%%,*}; cpulist=${cpulist#*,} ;;
            *) part=$cpulist; cpulist= ;;
        esac
        case "$part" in
            *-*) first=${part%%-*}; last=${part#*-} ;;
            *) first=$part; last=$part ;;
        esac
        case "$first$last" in ''|*[!0-9]*) return 1 ;; esac
        [ "$first" -le "$last" ] 2>/dev/null || return 1
        [ "$last" -le 7 ] 2>/dev/null || return 1
        cpu=$first
        while [ "$cpu" -le "$last" ] 2>/dev/null; do
            mask=$((mask | (1 << cpu)))
            cpu=$((cpu + 1))
        done
    done
    [ "$mask" -gt 0 ] || return 1
    hex=$(printf '%x' "$mask") || return 1
    printf '%s\n' "$hex"
}

_kyroo_taskset_mode() {
    local cpus taskset_bin probe_bin mask
    cpus=$1
    taskset_bin=$(command -v taskset 2>/dev/null) || return 1
    probe_bin=
    for probe_bin in /system/bin/true /usr/bin/true /bin/true; do
        [ -x "$probe_bin" ] && break
    done
    [ -n "$probe_bin" ] && [ -x "$probe_bin" ] || return 0
    if "$taskset_bin" -c "$cpus" "$probe_bin" >/dev/null 2>&1; then
        printf 'list\n'
        return 0
    fi
    mask=$(_kyroo_cpu_mask "$cpus") || return 0
    if "$taskset_bin" "$mask" "$probe_bin" >/dev/null 2>&1; then
        printf 'mask:%s\n' "$mask"
    fi
}

_kyroo_run_setup() {
    local cpus taskset_bin mode mask
    cpus=$(_kyroo_little_cpus)
    if [ -n "$cpus" ]; then
        taskset_bin=$(command -v taskset 2>/dev/null) || cpus=
        mode=$(_kyroo_taskset_mode "$cpus") || mode=
        case "$mode" in
            list)
                "$taskset_bin" -c "$cpus" "$@"
                return $?
                ;;
            mask:*)
                mask=${mode#mask:}
                "$taskset_bin" "$mask" "$@"
                return $?
                ;;
        esac
    fi
    "$@"
}

_kyroo_restore_zram_values() {
    local old_size old_algo dir swaps state
    old_size=$1
    old_algo=$2
    dir=$(_kyroo_zram_dir)
    _kyroo_zram_ready || return 1
    _kyroo_mount_check || return 1
    swaps=$(_kyroo_swap_state) || return 1
    _kyroo_parse_swap_state "$swaps"
    [ "${_KYROO_SWAP_COUNT:-1}" -eq 0 ] 2>/dev/null || return 1
    _kyroo_write 1 "$dir/reset" || return 1
    _kyroo_write "$old_algo" "$dir/comp_algorithm" || return 1
    [ "$old_size" = 0 ] && return 0
    _kyroo_write "$old_size" "$dir/disksize" &&
        [ "$(_kyroo_read "$dir/disksize")" = "$old_size" ] &&
        [ "$(_kyroo_comp_selected)" = "$old_algo" ]
}

memory_caps() {
    local dir disk comp current target swaps target_active target_size
    local algo_json comma tcp_current little disk_kib active_kib bbr
    tcp_current=$(_kyroo_read "$(_kyroo_path 'proc/sys/net/ipv4/tcp_congestion_control')") || tcp_current=
    _kyroo_valid_token "$tcp_current" || tcp_current=
    if _kyroo_tcp_supported bbr; then bbr=true; else bbr=false; fi
    dir=$(_kyroo_zram_dir)
    if ! _kyroo_zram_ready; then
        printf '{"algos":[],"preferred":null,"little":"","bbr":%s,"tcp":"%s","activeAlgo":"","activeKiB":0,"diskKiB":0}\n' "$bbr" "$tcp_current"
        return 0
    fi
    disk=$(_kyroo_read "$dir/disksize")
    case "$disk" in ''|*[!0-9]*) disk=0 ;; esac
    current=$(_kyroo_comp_selected 2>/dev/null) || current=
    target=$(_kyroo_choose_algorithm 2>/dev/null) || target=
    algo_json=
    comma=
    for comp in $(_kyroo_comp_tokens); do
        algo_json="$algo_json$comma\"$comp\""
        comma=,
    done
    swaps=$(_kyroo_swap_state 2>/dev/null) || swaps='-1 0'
    _kyroo_parse_swap_state "$swaps"
    target_active=${_KYROO_SWAP_TARGET:-0}
    target_size=${_KYROO_SWAP_KIB:-0}
    case "$target_size" in ''|*[!0-9]*) target_size=0 ;; esac
    disk_kib=$((disk / 1024))
    active_kib=0
    if [ "$target_active" = 1 ]; then active_kib=$target_size; fi
    little=$(_kyroo_little_cpus)
    case "$little" in *[!0-9,-]*) little= ;; esac
    printf '{"algos":[%s],"preferred":' "$algo_json"
    if [ -n "$target" ]; then printf '"%s"' "$target"; else printf 'null'; fi
    printf ',"little":"%s","bbr":%s,"tcp":"%s","activeAlgo":"%s","activeKiB":%s,"diskKiB":%s}\n' "$little" "$bbr" "$tcp_current" "$current" "$active_kib" "$disk_kib"
    return 0
}

memory_apply() {
    local requested size_bytes algorithm dir dev swaps count target_active current_size current_algo
    local mkswap_bin swapon_bin
    requested=${SIZE:-8}
    [ -n "$requested" ] || requested=8
    _kyroo_valid_size "$requested" || { _kyroo_mem_err 'ukuran ZRAM harus 4, 6, 8, 12, atau 24 GiB.'; return 1; }
    size_bytes=$(_kyroo_size_bytes "$requested") || return 1
    _kyroo_zram_ready || { _kyroo_mem_err 'ZRAM0 atau perangkat blok yang dikenal tidak tersedia.'; return 1; }
    algorithm=$(_kyroo_choose_algorithm) || { _kyroo_mem_err 'algoritma kompresi tidak didukung kernel.'; return 1; }
    dev=$(_kyroo_zram_dev)
    dir=$(_kyroo_zram_dir)
    swaps=$(_kyroo_swap_state) || { _kyroo_mem_err 'status swap tidak dapat dibaca; ZRAM tidak diubah.'; return 1; }
    _kyroo_parse_swap_state "$swaps"
    count=${_KYROO_SWAP_COUNT:-1}
    target_active=${_KYROO_SWAP_TARGET:-0}
    current_size=$(_kyroo_read "$dir/disksize")
    current_algo=$(_kyroo_comp_selected 2>/dev/null) || current_algo=
    if [ "$count" -gt 0 ] 2>/dev/null; then
        if [ "$count" -eq 1 ] && [ "$target_active" = 1 ] && [ "$current_size" = "$size_bytes" ] && [ "$current_algo" = "$algorithm" ]; then
            return 0
        fi
        _kyroo_mem_err 'swap aktif atau ambigu; perubahan ukuran ZRAM ditolak agar data swap tidak hilang.'
        return 1
    fi
    _kyroo_mount_check || { _kyroo_mem_err 'ZRAM ter-mount atau status mount tidak dapat dibaca; mkswap ditolak.'; return 1; }
    # Recheck within the parent transaction to reduce races with another caller.
    swaps=$(_kyroo_swap_state) || { _kyroo_mem_err 'status swap tidak dapat dibaca.'; return 1; }
    _kyroo_parse_swap_state "$swaps"
    if [ "${_KYROO_SWAP_COUNT:-1}" -ne 0 ] 2>/dev/null; then
        _kyroo_mem_err 'swap menjadi aktif selama pemeriksaan; ZRAM tidak diubah.'
        return 1
    fi
    _kyroo_tool_spec mkswap || return 1
    mkswap_bin=${_KYROO_TOOL_BIN:-}
    _kyroo_tool_spec swapon || return 1
    swapon_bin=${_KYROO_TOOL_BIN:-}
    if [ -z "$mkswap_bin" ] || [ -z "$swapon_bin" ]; then
        _kyroo_mem_err 'tool mkswap atau swapon tidak tersedia.'
        return 1
    fi
    current_size=$(_kyroo_read "$dir/disksize")
    case "$current_size" in ''|*[!0-9]*) _kyroo_mem_err 'nilai disksize tidak valid.'; return 1 ;; esac
    current_algo=$(_kyroo_comp_selected 2>/dev/null) || current_algo=
    _kyroo_valid_token "$current_algo" || { _kyroo_mem_err 'algoritma aktif tidak dapat dipastikan.'; return 1; }
    _kyroo_save_mem_state "$current_size" "$current_algo" || { _kyroo_mem_err 'state pemulihan tidak dapat disimpan.'; return 1; }

    if [ "$current_size" != "$size_bytes" ] || [ "$current_algo" != "$algorithm" ]; then
        if ! _kyroo_write 1 "$dir/reset" || ! _kyroo_write "$algorithm" "$dir/comp_algorithm" || ! _kyroo_write "$size_bytes" "$dir/disksize"; then
            _kyroo_restore_zram_values "$current_size" "$current_algo" 2>/dev/null || :
            _kyroo_mem_err 'konfigurasi ZRAM gagal; nilai sebelumnya dipulihkan bila aman.'
            return 1
        fi
    fi
    if [ "$(_kyroo_read "$dir/disksize")" != "$size_bytes" ] || [ "$(_kyroo_comp_selected 2>/dev/null)" != "$algorithm" ]; then
        _kyroo_restore_zram_values "$current_size" "$current_algo" 2>/dev/null || :
        _kyroo_mem_err 'kernel tidak menerima konfigurasi ZRAM yang diminta.'
        return 1
    fi
    # Check again immediately before invoking swapon. Never call swapoff here.
    swaps=$(_kyroo_swap_state) || swaps='-1 0'
    _kyroo_parse_swap_state "$swaps"
    if [ "${_KYROO_SWAP_COUNT:-1}" -ne 0 ] 2>/dev/null; then
        _kyroo_restore_zram_values "$current_size" "$current_algo" 2>/dev/null || :
        _kyroo_mem_err 'swap aktif terdeteksi sebelum aktivasi; ZRAM dipulihkan bila aman.'
        return 1
    fi
    _kyroo_mount_check || { _kyroo_mem_err 'Status mount berubah sebelum aktivasi.'; return 1; }
    if ! _kyroo_run_tool_setup mkswap "$dev" >/dev/null 2>&1; then
        _kyroo_restore_zram_values "$current_size" "$current_algo" 2>/dev/null || :
        _kyroo_mem_err 'mkswap gagal; konfigurasi ZRAM dipulihkan bila aman.'
        return 1
    fi
    if ! _kyroo_run_tool_setup swapon "$dev" >/dev/null 2>&1; then
        _kyroo_restore_zram_values "$current_size" "$current_algo" 2>/dev/null || :
        _kyroo_mem_err 'swapon gagal; konfigurasi ZRAM dipulihkan bila aman.'
        return 1
    fi
    swaps=$(_kyroo_swap_state) || swaps='-1 0'
    _kyroo_parse_swap_state "$swaps"
    if [ "${_KYROO_SWAP_COUNT:-0}" -ne 1 ] 2>/dev/null || [ "${_KYROO_SWAP_TARGET:-0}" != 1 ]; then
        # If activation succeeded but procfs is ambiguous, do not reset a possibly active swap.
        _kyroo_mem_err 'swapon berjalan tetapi status swap tidak dapat dipastikan; ZRAM dibiarkan utuh.'
        return 1
    fi
    return 0
}

memory_restore() {
    local swaps
    _kyroo_load_mem_state || {
        [ -f "${STATE%/}/memory.state" ] || return 0
        _kyroo_mem_err 'state pemulihan ZRAM rusak; tidak ada perubahan dilakukan.'
        return 1
    }
    swaps=$(_kyroo_swap_state) || { _kyroo_mem_err 'status swap tidak dapat dibaca; restore ditolak.'; return 1; }
    _kyroo_parse_swap_state "$swaps"
    if [ "${_KYROO_SWAP_COUNT:-1}" -ne 0 ] 2>/dev/null; then
        _kyroo_mem_err 'ZRAM masih dipakai swap; restore ukuran memerlukan reboot agar aman.'
        return 1
    fi
    if ! _kyroo_restore_zram_values "$_KYROO_OLD_DISKSIZE" "$_KYROO_OLD_ALGORITHM"; then
        _kyroo_mem_err 'nilai ZRAM lama tidak berhasil dipulihkan.'
        return 1
    fi
    rm -f "${STATE%/}/memory.state" 2>/dev/null || { _kyroo_mem_err 'state lama tidak dapat dihapus.'; return 1; }
    return 0
}

tcp_apply() {
    local requested path available current
    requested=${BBR:-1}
    [ -n "$requested" ] || requested=1
    case "$requested" in
        0) return 0 ;;
        1) ;;
        *) _kyroo_mem_err 'opsi BBR harus 0 atau 1.'; return 1 ;;
    esac
    path=$(_kyroo_path 'proc/sys/net/ipv4/tcp_congestion_control')
    available=$(_kyroo_path 'proc/sys/net/ipv4/tcp_available_congestion_control')
    [ -r "$available" ] && [ -e "$path" ] || { _kyroo_mem_err 'kontrol TCP kernel tidak tersedia.'; return 1; }
    _kyroo_tcp_supported bbr || { _kyroo_mem_err 'BBR tidak didukung kernel; algoritma TCP tidak diubah.'; return 1; }
    current=$(_kyroo_read "$path") || { _kyroo_mem_err 'algoritma TCP aktif tidak dapat dibaca.'; return 1; }
    [ "$current" = bbr ] && return 0
    _kyroo_valid_token "$current" || { _kyroo_mem_err 'algoritma TCP aktif tidak valid.'; return 1; }
    _kyroo_save_tcp_state "$current" || { _kyroo_mem_err 'state pemulihan TCP tidak dapat disimpan.'; return 1; }
    if ! _kyroo_write bbr "$path" || [ "$(_kyroo_read "$path")" != bbr ]; then
        _kyroo_write "$current" "$path" 2>/dev/null || :
        _kyroo_mem_err 'kernel menolak BBR; nilai TCP sebelumnya dipulihkan.'
        return 1
    fi
    return 0
}

tcp_restore() {
    local path
    _kyroo_load_tcp_state || {
        [ -f "${STATE%/}/tcp.state" ] || return 0
        _kyroo_mem_err 'state pemulihan TCP rusak; tidak ada perubahan dilakukan.'
        return 1
    }
    path=$(_kyroo_path 'proc/sys/net/ipv4/tcp_congestion_control')
    if ! _kyroo_tcp_supported "$_KYROO_OLD_CC"; then
        _kyroo_mem_err 'algoritma TCP sebelumnya tidak lagi tersedia.'
        return 1
    fi
    if ! _kyroo_write "$_KYROO_OLD_CC" "$path" || [ "$(_kyroo_read "$path")" != "$_KYROO_OLD_CC" ]; then
        _kyroo_mem_err 'algoritma TCP sebelumnya tidak berhasil dipulihkan.'
        return 1
    fi
    rm -f "${STATE%/}/tcp.state" 2>/dev/null || { _kyroo_mem_err 'state TCP lama tidak dapat dihapus.'; return 1; }
    return 0
}
