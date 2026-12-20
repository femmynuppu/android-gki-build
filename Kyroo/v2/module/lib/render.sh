#!/system/bin/sh
# shellcheck shell=sh disable=SC3043,SC3045
# Reversible affinity for a small, explicit set of foreground render threads.
# This never edits cpusets, governors, scheduler policy, or thermal controls.

_kyroo_render_path() {
    case "${SYSROOT:-}" in
        ""|/) printf '%s\n' "$1" ;;
        *) printf '%s%s\n' "${SYSROOT%/}" "$1" ;;
    esac
}

_kyroo_render_uint() {
    case "${1:-}" in ''|*[!0-9]*) return 1 ;; esac
    [ "${#1}" -le 12 ] && [ "$1" -gt 0 ] 2>/dev/null
}

_kyroo_render_package_valid() {
    case "${1:-}" in
        ''|*[!A-Za-z0-9_.]*) return 1 ;;
    esac
    printf '%s\n' "$1" | awk '
        /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/ && length($0)<=150 {ok=1}
        END {exit !ok}'
}

_kyroo_render_thread_name() {
    case "${1:-}" in
        RenderThread|UnityGfxDeviceW|GfxDeviceWorker) return 0 ;;
        *) return 1 ;;
    esac
}

# Return a canonical Linux CPU list, rejecting malformed or unbounded input.
_kyroo_render_normalize_cpus() {
    case "${1:-}" in ''|*[!0-9,-]*|,*|*,|*,,*) return 1 ;; esac
    printf '%s\n' "$1" | awk -F, '
        {
            for (i=1; i<=NF; i++) {
                n=split($i, r, "-")
                if (n<1 || n>2 || r[1] !~ /^[0-9]+$/ || (n==2 && r[2] !~ /^[0-9]+$/)) exit 1
                lo=r[1]+0; hi=(n==2 ? r[2]+0 : lo)
                # Toybox taskset accepts a machine-word hexadecimal mask. The
                # target Xiaomi 13T has eight CPUs, and this helper refuses a
                # mask that cannot be represented safely on its 64-bit ABI.
                if (lo>hi || hi>62) exit 1
                for (v=lo; v<=hi; v++) present[v]=1
            }
        }
        END {
            sep=""
            for (i=0; i<=255; i++) if (present[i]) {
                if (!inside) {lo=i; hi=i; inside=1}
                else if (i==hi+1) hi=i
                else {printf "%s%s", sep, (lo==hi?lo:lo "-" hi); sep=","; lo=i; hi=i}
            }
            if (inside) printf "%s%s", sep, (lo==hi?lo:lo "-" hi)
            if (!sep && !inside) exit 1
            printf "\n"
        }' 2>/dev/null
}

_kyroo_render_big_intersection() {
    local list
    list=$(printf '%s\n' "$1" | awk -F, '
        {
            for (i=1; i<=NF; i++) {
                n=split($i,r,"-"); lo=r[1]+0; hi=(n==2?r[2]+0:lo)
                for (v=lo;v<=hi;v++) if(v>=4 && v<=7) present[v]=1
            }
        }
        END {
            sep=""; inside=0
            for(v=4;v<=7;v++) if(present[v]) {
                if (!inside) {lo=v; hi=v; inside=1}
                else if(v==hi+1) hi=v
                else {printf "%s%s",sep,(lo==hi?lo:lo "-" hi);sep=",";lo=v;hi=v}
            }
            if(inside) printf "%s%s",sep,(lo==hi?lo:lo "-" hi)
            if(inside) printf "\n"
        }')
    [ -n "$list" ] || return 1
    _kyroo_render_normalize_cpus "$list"
}

_kyroo_render_boot_id() {
    local value
    value=$(cat "$(_kyroo_render_path /proc/sys/kernel/random/boot_id)" 2>/dev/null) || return 1
    case "$value" in ''|*[!0-9a-fA-F-]*) return 1 ;; esac
    [ "${#value}" -ge 16 ] && [ "${#value}" -le 64 ] || return 1
    printf '%s\n' "$value"
}

_kyroo_render_stat_start() {
    # comm is parenthesized and can contain spaces. Parse the fields after its
    # final closing parenthesis. starttime is field 22, index 20 from state.
    [ -r "$1" ] || return 1
    awk '{line=$0; sub(/^.*\) /,"",line); n=split(line,a,/ +/); if(n>=20 && a[20]~/^[0-9]+$/) print a[20]}' "$1" 2>/dev/null
}

_kyroo_render_taskset_bin() {
    if [ -n "${SYSROOT:-}" ]; then
        command -v taskset 2>/dev/null
    else
        [ -x /system/bin/taskset ] && printf '%s\n' /system/bin/taskset
    fi
}

_kyroo_render_affinity() {
    local bin pid tid mask key value rest lo hi cpu current oldifs part
    bin=$(_kyroo_render_taskset_bin) || return 1
    [ "$#" -ge 2 ] || return 2
    pid=$1 tid=$2
    if [ "$#" -eq 2 ]; then
        current=
        while read -r key value rest; do
            [ "$key" = Cpus_allowed_list: ] || continue
            current=$value
            break
        done < "$(_kyroo_render_path "/proc/$pid/task/$tid/status")"
        [ -n "$current" ] || return 1
        _kyroo_render_normalize_cpus "$current"
    elif [ "$#" -eq 3 ]; then
        current=$(_kyroo_render_normalize_cpus "$3") || return 1
        mask=0
        oldifs=$IFS
        IFS=,
        for part in $current; do
            case "$part" in
                *-*) lo=${part%-*}; hi=${part#*-} ;;
                *) lo=$part; hi=$part ;;
            esac
            cpu=$lo
            while [ "$cpu" -le "$hi" ]; do
                mask=$((mask | (1 << cpu)))
                cpu=$((cpu + 1))
            done
        done
        IFS=$oldifs
        [ "$mask" -gt 0 ] || return 1
        # Toybox uses a hexadecimal CPU mask for a TID. It does not support
        # Linux util-linux's -pc LIST syntax.
        "$bin" -p "$(printf '%x' "$mask")" "$tid" >/dev/null 2>&1
    else
        return 2
    fi
}

_kyroo_render_uid_for_package() {
    local output uid
    command -v cmd >/dev/null 2>&1 || return 1
    if [ -z "${SYSROOT:-}" ]; then
        output=$(timeout 2 cmd package list packages -U --user 0 "$1" 2>/dev/null) || return 1
    else
        output=$(cmd package list packages -U --user 0 "$1" 2>/dev/null) || return 1
    fi
    uid=$(printf '%s\n' "$output" | awk -v p="package:$1" '
        $1==p {for(i=1;i<=NF;i++) if($i~/^uid:[0-9]+$/){sub(/^uid:/,"",$i); print $i; exit}}')
    case "$uid" in ''|*[!0-9]*) return 1 ;; esac
    [ "$uid" -ge 10000 ] 2>/dev/null || return 1
    printf '%s\n' "$uid"
}

_kyroo_render_process_package() {
    local first
    [ -r "$1/cmdline" ] || return 1
    IFS= read -r -d '' first < "$1/cmdline" || [ -n "$first" ] || return 1
    case "$first" in "$2"|"$2":*) return 0 ;; esac
    return 1
}

_kyroo_render_process_uid() {
    local key uid rest
    [ -r "$1/status" ] || return 1
    while read -r key uid rest; do
        [ "$key" = Uid: ] || continue
        case "$uid" in ''|*[!0-9]*) return 1 ;; esac
        printf '%s\n' "$uid"
        return 0
    done < "$1/status"
    return 1
}

_kyroo_render_identity() {
    local proc tid pkg ps ts comm expect_boot expect_uid expect_pkg expect_ps expect_ts expect_comm boot
    proc=$1 tid=$2 expect_ps=$3 expect_ts=$4 expect_uid=$5 expect_boot=$6 expect_pkg=$7 expect_comm=${8:-}
    boot=$(_kyroo_render_boot_id) || return 1
    [ "$boot" = "$expect_boot" ] || return 1
    _kyroo_render_uint "$proc" && _kyroo_render_uint "$tid" || return 1
    pkg=$(_kyroo_render_process_uid "$(_kyroo_render_path "/proc/$proc")") || return 1
    [ "$pkg" = "$expect_uid" ] || return 1
    _kyroo_render_process_package "$(_kyroo_render_path "/proc/$proc")" "$expect_pkg" || return 1
    ps=$(_kyroo_render_stat_start "$(_kyroo_render_path "/proc/$proc/stat")") || return 1
    [ "$ps" = "$expect_ps" ] || return 1
    ts=$(_kyroo_render_stat_start "$(_kyroo_render_path "/proc/$proc/task/$tid/stat")") || return 1
    [ "$ts" = "$expect_ts" ] || return 1
    if [ -n "$expect_comm" ]; then
        IFS= read -r comm < "$(_kyroo_render_path "/proc/$proc/task/$tid/comm")" || return 1
        [ "$comm" = "$expect_comm" ] || return 1
    fi
}

_kyroo_render_state_write() {
    local value
    value=$1
    case "$value" in active|idle|waiting|unavailable) ;; *) return 1 ;; esac
    [ -n "${STATE:-}" ] && [ ! -L "$STATE" ] || return 1
    mkdir -p "$STATE" 2>/dev/null || return 1
    chmod 0700 "$STATE" 2>/dev/null || true
    [ ! -L "$STATE/routing" ] || return 1
    if [ "$(cat "$STATE/routing" 2>/dev/null)" = "$value" ]; then return 0; fi
    [ ! -L "$STATE/routing.new.$$" ] || return 1
    (umask 077; printf '%s\n' "$value" > "$STATE/routing.new.$$") || return 1
    mv -f "$STATE/routing.new.$$" "$STATE/routing" 2>/dev/null || { rm -f "$STATE/routing.new.$$"; return 1; }
    chmod 0600 "$STATE/routing" 2>/dev/null || true
}

_kyroo_render_was_recorded() {
    awk -v p="$1" -v t="$2" '$1==p && $2==t {found=1} END {exit !found}' "$3" 2>/dev/null
}

_kyroo_render_restore_record() {
    local proc tid ps ts uid boot pkg comm original target current
    proc=$1 tid=$2 ps=$3 ts=$4 uid=$5 boot=$6 pkg=$7 comm=$8 original=$9 target=${10}
    _kyroo_render_identity "$proc" "$tid" "$ps" "$ts" "$uid" "$boot" "$pkg" "$comm" || return 1
    current=$(_kyroo_render_affinity "$proc" "$tid") || return 1
    [ "$current" = "$target" ] || return 0
    _kyroo_render_affinity "$proc" "$tid" "$original" || return 1
    _kyroo_render_identity "$proc" "$tid" "$ps" "$ts" "$uid" "$boot" "$pkg" "$comm" || return 1
    current=$(_kyroo_render_affinity "$proc" "$tid") || return 1
    [ "$current" = "$original" ]
}

# Caller supplies the already validated foreground package, or an empty value
# when it leaves the foreground. State records are private, numeric and scoped
# to the boot, app UID, process start time, and thread start time.
render_sync() {
    local pkg boot uid root state_file tmp failed routed found no_target uid_missing candidate_pids drift
    local proc tid ps ts saved_uid saved_boot saved_pkg comm original target current extra root_proc root_task part
    pkg=${1:-}
    if [ -n "$pkg" ] && ! _kyroo_render_package_valid "$pkg"; then
        _kyroo_render_state_write unavailable || :
        return 2
    fi
    _kyroo_render_taskset_bin >/dev/null || {
        _kyroo_render_state_write unavailable || :
        return 0
    }
    boot=$(_kyroo_render_boot_id) || {
        _kyroo_render_state_write unavailable || :
        return 0
    }
    [ -n "${STATE:-}" ] && [ ! -L "$STATE" ] || return 1
    mkdir -p "$STATE" 2>/dev/null || return 1
    chmod 0700 "$STATE" 2>/dev/null || true
    state_file=$STATE/render
    [ ! -L "$state_file" ] || { _kyroo_render_state_write unavailable || :; return 0; }
    [ ! -e "$state_file" ] || [ -f "$state_file" ] || { _kyroo_render_state_write unavailable || :; return 0; }
    tmp=$STATE/render.new.$$
    [ ! -L "$tmp" ] || return 1
    (umask 077; : > "$tmp") || return 1
    chmod 0600 "$tmp" 2>/dev/null || true
    failed=0 routed=0 found=0 no_target=0 uid_missing=0 drift=0
    root=$(_kyroo_render_path /proc)
    if [ -n "$pkg" ]; then
        uid=$(_kyroo_render_uid_for_package "$pkg") || { uid=; uid_missing=1; }
        if [ "$uid_missing" = 1 ]; then pkg=; fi
    else
        uid=
    fi

    # Reconcile prior ownership first. Restore only when the current affinity
    # still equals KYRO's recorded mask, so changes by Android remain intact.
    if [ -e "$state_file" ]; then
        while IFS=' ' read -r proc tid ps ts saved_uid saved_boot saved_pkg comm original target extra; do
            [ -n "$proc$tid$ps$ts$saved_uid$saved_boot$saved_pkg$comm$original$target" ] || continue
            if [ -n "$extra" ] || ! _kyroo_render_uint "$proc" || ! _kyroo_render_uint "$tid" ||
                ! _kyroo_render_uint "$ps" || ! _kyroo_render_uint "$ts" ||
                ! _kyroo_render_uint "$saved_uid" || ! _kyroo_render_package_valid "$saved_pkg" ||
                ! _kyroo_render_thread_name "$comm"; then
                continue
            fi
            original=$(_kyroo_render_normalize_cpus "$original") || continue
            target=$(_kyroo_render_normalize_cpus "$target") || continue
            [ "$(_kyroo_render_big_intersection "$original")" = "$target" ] || continue
            if [ "$saved_boot" != "$boot" ] ||
                ! _kyroo_render_identity "$proc" "$tid" "$ps" "$ts" "$saved_uid" "$saved_boot" "$saved_pkg" "$comm"; then
                continue
            fi
            current=$(_kyroo_render_affinity "$proc" "$tid") || {
                printf '%s %s %s %s %s %s %s %s %s %s\n' "$proc" "$tid" "$ps" "$ts" "$saved_uid" "$saved_boot" "$saved_pkg" "$comm" "$original" "$target" >> "$tmp" || :
                failed=1
                continue
            }
            if [ "$pkg" = "$saved_pkg" ]; then
                if [ "$current" = "$target" ]; then
                    printf '%s %s %s %s %s %s %s %s %s %s\n' "$proc" "$tid" "$ps" "$ts" "$saved_uid" "$saved_boot" "$saved_pkg" "$comm" "$original" "$target" >> "$tmp" || failed=1
                    routed=1
                else
                    # Keep a tombstone for this foreground game. Android may
                    # have changed affinity after KYRO's write. Do not fight
                    # that change or rediscover and pin this TID again.
                    printf '%s %s %s %s %s %s %s %s %s %s\n' "$proc" "$tid" "$ps" "$ts" "$saved_uid" "$saved_boot" "$saved_pkg" "$comm" "$original" "$target" >> "$tmp" || failed=1
                    drift=1
                fi
            else
                if [ "$current" = "$target" ]; then
                    if _kyroo_render_restore_record "$proc" "$tid" "$ps" "$ts" "$saved_uid" "$saved_boot" "$saved_pkg" "$comm" "$original" "$target"; then
                        :
                    else
                        # Retain ownership when restoration is still needed so
                        # the next monitor tick can retry it safely.
                        printf '%s %s %s %s %s %s %s %s %s %s\n' "$proc" "$tid" "$ps" "$ts" "$saved_uid" "$saved_boot" "$saved_pkg" "$comm" "$original" "$target" >> "$tmp" || :
                        failed=1
                    fi
                fi
            fi
        done < "$state_file"
    fi

    if [ -n "$pkg" ]; then
        command -v pidof >/dev/null 2>&1 || {
            failed=1
            pkg=
        }
        if [ -n "$pkg" ]; then
        candidate_pids=$(pidof "$pkg" 2>/dev/null) || candidate_pids=
        case "$candidate_pids" in *[!0-9[:space:]]*) candidate_pids= ;; esac
        for proc in $candidate_pids; do
            _kyroo_render_uint "$proc" || continue
            root_proc=$root/$proc
            [ -d "$root_proc" ] || continue
            _kyroo_render_process_package "$root_proc" "$pkg" || continue
            [ "$(_kyroo_render_process_uid "$root_proc")" = "$uid" ] || continue
            ps=$(_kyroo_render_stat_start "$root_proc/stat") || continue
            _kyroo_render_uint "$ps" || continue
            for root_task in "$root_proc"/task/[0-9]*; do
                [ -d "$root_task" ] || continue
                tid=${root_task##*/}
                _kyroo_render_uint "$tid" || continue
                IFS= read -r comm < "$root_task/comm" || continue
                _kyroo_render_thread_name "$comm" || continue
                found=1
                _kyroo_render_was_recorded "$proc" "$tid" "$state_file" && continue
                ts=$(_kyroo_render_stat_start "$root_task/stat") || continue
                _kyroo_render_uint "$ts" || continue
                current=$(_kyroo_render_affinity "$proc" "$tid") || { failed=1; continue; }
                target=$(_kyroo_render_big_intersection "$current")
                if [ -z "$target" ]; then no_target=1; continue; fi
                if [ "$target" = "$current" ]; then
                    routed=1
                    continue
                fi
                # Recheck identity immediately before changing a thread.
                _kyroo_render_identity "$proc" "$tid" "$ps" "$ts" "$uid" "$boot" "$pkg" "$comm" || continue
                if _kyroo_render_affinity "$proc" "$tid" "$target" &&
                    _kyroo_render_identity "$proc" "$tid" "$ps" "$ts" "$uid" "$boot" "$pkg" "$comm" &&
                    [ "$(_kyroo_render_affinity "$proc" "$tid")" = "$target" ]; then
                    printf '%s %s %s %s %s %s %s %s %s %s\n' "$proc" "$tid" "$ps" "$ts" "$uid" "$boot" "$pkg" "$comm" "$current" "$target" >> "$tmp" || failed=1
                    routed=1
                else
                    failed=1
                fi
            done
        done
        fi
    fi

    if [ -s "$tmp" ]; then
        if [ -f "$state_file" ] && cmp -s "$tmp" "$state_file"; then
            rm -f "$tmp"
        else
            mv -f "$tmp" "$state_file" 2>/dev/null || { rm -f "$tmp"; return 1; }
            chmod 0600 "$state_file" 2>/dev/null || true
        fi
    else
        rm -f "$tmp"
        [ ! -L "$state_file" ] || return 1
        rm -f "$state_file"
    fi
    if [ "$failed" = 1 ] || [ "$drift" = 1 ] || { [ "$found" = 1 ] && [ "$routed" = 0 ] && [ "$no_target" = 1 ]; }; then
        _kyroo_render_state_write unavailable || :
    elif [ "$routed" = 1 ]; then
        _kyroo_render_state_write active || :
    elif [ "$uid_missing" = 1 ]; then
        _kyroo_render_state_write unavailable || :
    elif [ -n "$pkg" ]; then
        _kyroo_render_state_write waiting || :
    else
        _kyroo_render_state_write idle || :
    fi
    [ "$failed" = 0 ] || return 1
    return 0
}
