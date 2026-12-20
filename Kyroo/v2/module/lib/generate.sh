#!/system/bin/sh
# shellcheck shell=sh disable=SC3043
# Read-only hardware discovery and conservative profile suggestions.
# This library never writes to sysfs or module state.

: "${SYSROOT:=}"
: "${STATE:=/data/adb/kyroo_13t}"

_kyroo_gen_path() {
    case "${SYSROOT:-}" in
        ""|/) printf '%s\n' "$1" ;;
        *) printf '%s%s\n' "${SYSROOT%/}" "$1" ;;
    esac
}

_kyroo_gen_uint() {
    case "${1:-}" in ""|*[!0-9]*) return 1 ;; *) return 0 ;; esac
}

_kyroo_gen_read_uint() {
    local value
    [ -r "$1" ] || return 1
    value=$(cat "$1" 2>/dev/null | tr -d '[:space:]') || return 1
    _kyroo_gen_uint "$value" && [ "${#value}" -le 10 ] || return 1
    value=$(printf '%s\n' "$value" | sed 's/^0*//')
    [ -n "$value" ] || value=0
    printf '%s\n' "$value"
}

_kyroo_gen_steps() {
    local file values minimum ceiling
    file=$1 minimum=$2 ceiling=$3
    [ -r "$file" ] || return 1
    values=$(cat "$file" 2>/dev/null) || return 1
    case "$values" in *[!0-9[:space:]]*) return 1 ;; esac
    [ -n "$(printf '%s' "$values" | tr -d '[:space:]')" ] || return 1
    printf '%s\n' "$values" | awk -v minimum="$minimum" -v ceiling="$ceiling" '
        {
            for (i=1;i<=NF;i++) {
                if ($i !~ /^[1-9][0-9]*$/ || length($i)>10) { bad=1; continue }
                if (($i+0)>=minimum && ($i+0)<=ceiling && !seen[$i]++) {
                    out=out (out?" ":"") $i
                }
            }
        }
        END { if (bad || !out) exit 1; print out }
    '
}

_kyroo_gen_max_step() {
    local values
    [ -r "$1" ] || return 1
    values=$(cat "$1" 2>/dev/null) || return 1
    case "$values" in *[!0-9[:space:]]*) return 1 ;; esac
    printf '%s\n' "$values" | awk '
        {for(i=1;i<=NF;i++) {
            if($i !~ /^[1-9][0-9]*$/ || length($i)>10) bad=1
            if($i+0>max) max=$i+0
        }}
        END {if(bad || !max) exit 1; printf "%.0f",max}
    '
}

_kyroo_gen_owned_ceiling() {
    local id kind current maximum boot record original applied session
    id=$1 kind=$2 current=$3 maximum=$4
    boot=$(_kyroo_gen_path /proc/sys/kernel/random/boot_id)
    [ -r "$boot" ] || { printf '%s\n' "$current"; return 0; }
    IFS= read -r boot_id < "$boot" || { printf '%s\n' "$current"; return 0; }
    case "$boot_id" in ""|*[!A-Fa-f0-9-]*) printf '%s\n' "$current"; return 0 ;; esac
    case "$kind" in
        cpu) record=$STATE/clock_cpu_policy$id ;;
        gpu)
            case "$id" in 13000000.mali) record=$STATE/clock_gpu_mali ;; *) record=$STATE/clock_gpu_$id ;; esac ;;
        *) printf '%s\n' "$current"; return 0 ;;
    esac
    [ -f "$record" ] && [ ! -L "$record" ] || { printf '%s\n' "$current"; return 0; }
    IFS=' ' read -r original applied session < "$record" || { printf '%s\n' "$current"; return 0; }
    if _kyroo_gen_uint "$original" && _kyroo_gen_uint "$applied" &&
       [ "$session" = "$boot_id" ] && [ "$applied" = "$current" ] &&
       [ "$original" -ge "$applied" ]; then
        if [ "$maximum" -gt 0 ] && [ "$original" -gt "$maximum" ]; then original=$maximum; fi
        printf '%s\n' "$original"
    else
        printf '%s\n' "$current"
    fi
}

_kyroo_gen_pick() {
    local steps ceiling minimum percent
    steps=$1 ceiling=$2 minimum=$3 percent=$4
    awk -v steps="$steps" -v ceiling="$ceiling" -v minimum="$minimum" -v percent="$percent" '
        BEGIN {
            cap=int(ceiling*percent/100)
            n=split(steps,a," ")
            for(i=1;i<=n;i++) if(a[i]+0>=minimum && a[i]+0<=cap && a[i]+0>best) best=a[i]+0
            if(best>0) printf "%.0f",best; else exit 1
        }
    '
}

_kyroo_gen_json_steps() {
    local steps first value
    steps=$1 first=1
    printf '['
    for value in $steps; do
        _kyroo_gen_uint "$value" || continue
        if [ "$first" = 1 ]; then printf '%s' "$value"; first=0
        else printf ',%s' "$value"; fi
    done
    printf ']'
}

_kyroo_gen_safe_name() {
    printf '%s' "${1:-unknown}" | LC_ALL=C sed 's/[^A-Za-z0-9._ -]/?/g' | cut -c 1-80
}

_kyroo_gen_cpu_list() {
    local file
    for file in "$1/related_cpus" "$1/affected_cpus"; do
        [ -r "$file" ] || continue
        awk -F '[,[:space:]]+' '
        {for(i=1;i<=NF;i++){
            if ($i=="") continue
            if ($i !~ /^[0-9]+(-[0-9]+)?$/) {bad=1;exit}
            n=split($i,a,"-")
            high=n==2?a[2]+0:a[1]+0
            if(high>255 || a[1]+0>high) {bad=1;exit}
            for(k=a[1]+0;k<=high;k++) present[k]=1
        }}
        END {
            if(bad) exit 1
            for(i=0;i<=255;i++) if(present[i]){
                first=i
                while(present[i+1]) i++
                printf "%s%d",sep,first
                if(i>first) printf "-%d",i
                sep=","
            }
            if(!sep) exit 1
            print ""
        }' "$file" && return 0
    done
    return 1
}

_kyroo_gen_gpu_nodes() {
    local root node base name lower
    root=$(_kyroo_gen_path /sys/class/devfreq)
    for node in "$root"/*; do
        [ -d "$node" ] || continue
        base=$(basename "$node")
        name=$base
        if [ -r "$node/name" ]; then
            name=$(cat "$node/name" 2>/dev/null | tr -d '\r\n')
            [ -n "$name" ] || name=$base
        fi
        lower=$(printf '%s %s' "$base" "$name" | tr '[:upper:]' '[:lower:]')
        case "$lower" in *gpu*|*mali*) ;; *) continue ;; esac
        case "$base" in ""|*[!A-Za-z0-9_.-]*) continue ;; esac
        [ -n "$( _kyroo_gen_read_uint "$node/max_freq" )" ] || continue
        [ -r "$node/available_frequencies" ] || continue
        printf '%s\n' "$node"
    done
}

generate_profile() {
    local cpu_root policy id cpus hwmax runtime ceiling minimum steps
    local cpu_json sep cpu_count capacity_file capacity_layout
    local p_bal p_bat p_eco g_bal g_bat g_eco node base name current_gpu hw_gpu ceiling_gpu min_gpu gpu_steps
    local gpu_json gpu_count total_kib class zram topology custom_ok custom_bal custom_bat custom_eco
    local p0b p4b p7b p0t p4t p7t p0e p4e p7e gpuset
    local capfile capvalue capacity_values cpu_node cpu_nodes capacity_count capacity_bad capacity_unique

    cpu_root=$(_kyroo_gen_path /sys/devices/system/cpu/cpufreq)
    cpu_json='' sep='' cpu_count=0 capacity_file=$(_kyroo_gen_path /sys/devices/system/cpu)
    capacity_layout=unknown
    capacity_values='' cpu_nodes=0 capacity_count=0 capacity_bad=0
    for cpu_node in "$capacity_file"/cpu[0-9]*; do
        [ -d "$cpu_node" ] || continue
        base=$(basename "$cpu_node")
        case "$base" in cpu[0-9]*) ;; *) continue ;; esac
        case "${base#cpu}" in *[!0-9]*|'') continue ;; esac
        cpu_nodes=$((cpu_nodes+1))
        capfile=$cpu_node/cpu_capacity
        [ -r "$capfile" ] || { capacity_bad=1; continue; }
        capvalue=$(_kyroo_gen_read_uint "$capfile") || { capacity_bad=1; continue; }
        capacity_count=$((capacity_count+1))
        case " $capacity_values " in *" $capvalue "*) ;; *) capacity_values="${capacity_values}${capacity_values:+ }$capvalue" ;; esac
    done
    if [ "$cpu_nodes" -gt 0 ] && [ "$capacity_bad" = 0 ] && [ "$capacity_count" = "$cpu_nodes" ] && [ -n "$capacity_values" ]; then
        capacity_unique=$(printf '%s\n' "$capacity_values" | awk '{print NF}')
        if [ "$capacity_unique" = 1 ]; then capacity_layout=uniform; else capacity_layout=heterogeneous; fi
    fi

    custom_ok=1
    p0b='' p4b='' p7b='' p0t='' p4t='' p7t='' p0e='' p4e='' p7e='' gpuset=''
    for policy in "$cpu_root"/policy[0-9]*; do
        [ -d "$policy" ] || continue
        base=$(basename "$policy")
        case "$base" in policy[0-9]*) id=${base#policy} ;; *) continue ;; esac
        case "$id" in *[!0-9]*|'') continue ;; esac
        runtime=$(_kyroo_gen_read_uint "$policy/scaling_max_freq") || continue
        hwmax=$(_kyroo_gen_read_uint "$policy/cpuinfo_max_freq") || hwmax=$runtime
        [ "$hwmax" -le 0 ] && continue
        [ "$runtime" -gt "$hwmax" ] && runtime=$hwmax
        ceiling=$(_kyroo_gen_owned_ceiling "$id" cpu "$runtime" "$hwmax") || ceiling=$runtime
        [ "$ceiling" -gt "$hwmax" ] && ceiling=$hwmax
        minimum=$(_kyroo_gen_read_uint "$policy/scaling_min_freq") || minimum=0
        steps=$(_kyroo_gen_steps "$policy/scaling_available_frequencies" "$minimum" "$ceiling") || continue
        cpus=$(_kyroo_gen_cpu_list "$policy") || cpus=''
        p_bal=$(_kyroo_gen_pick "$steps" "$ceiling" "$minimum" 85) || p_bal=
        p_bat=$(_kyroo_gen_pick "$steps" "$ceiling" "$minimum" 70) || p_bat=
        p_eco=$(_kyroo_gen_pick "$steps" "$ceiling" "$minimum" 55) || p_eco=
        [ -n "$p_bal$p_bat$p_eco" ] || continue
        cpu_json="${cpu_json}${sep}{\"id\":\"$base\",\"cpus\":"
        if [ -n "$cpus" ]; then cpu_json="${cpu_json}\"$cpus\""; else cpu_json="${cpu_json}null"; fi
        cpu_json="${cpu_json},\"maxKHz\":$hwmax,\"runtimeMaxKHz\":$runtime,\"ceilingKHz\":$ceiling,\"minKHz\":$minimum,\"stepsKHz\":$(_kyroo_gen_json_steps "$steps"),\"profiles\":{\"balanced\":${p_bal:-null},\"battery\":${p_bat:-null},\"eco\":${p_eco:-null}}}"
        sep=, cpu_count=$((cpu_count+1))
        case "$base" in
            policy0) p0b=$p_bal p0t=$p_bat p0e=$p_eco ;;
            policy4) p4b=$p_bal p4t=$p_bat p4e=$p_eco ;;
            policy7) p7b=$p_bal p7t=$p_bat p7e=$p_eco ;;
            *) custom_ok=0 ;;
        esac
    done
    [ "$cpu_count" -gt 0 ] || return 1
    case "$cpu_count" in 1) topology=single-cluster ;; 2) topology=dual-cluster ;; 3) topology=tri-cluster ;; *) topology=multi-cluster ;; esac

    gpu_json='' sep='' gpu_count=0
    for node in $(_kyroo_gen_gpu_nodes); do
        base=$(basename "$node")
        name=$base
        [ -r "$node/name" ] && name=$(cat "$node/name" 2>/dev/null | tr -d '\r\n')
        name=$(_kyroo_gen_safe_name "$name")
        current_gpu=$(_kyroo_gen_read_uint "$node/max_freq") || continue
        hw_gpu=$(_kyroo_gen_max_step "$node/available_frequencies") || hw_gpu=
        [ -n "$hw_gpu" ] || hw_gpu=$current_gpu
        [ "$current_gpu" -gt "$hw_gpu" ] && current_gpu=$hw_gpu
        ceiling_gpu=$(_kyroo_gen_owned_ceiling "$base" gpu "$current_gpu" "$hw_gpu") || ceiling_gpu=$current_gpu
        [ "$ceiling_gpu" -gt "$hw_gpu" ] && ceiling_gpu=$hw_gpu
        min_gpu=$(_kyroo_gen_read_uint "$node/min_freq") || min_gpu=0
        gpu_steps=$(_kyroo_gen_steps "$node/available_frequencies" "$min_gpu" "$ceiling_gpu") || continue
        g_bal=$(_kyroo_gen_pick "$gpu_steps" "$ceiling_gpu" "$min_gpu" 85) || g_bal=
        g_bat=$(_kyroo_gen_pick "$gpu_steps" "$ceiling_gpu" "$min_gpu" 70) || g_bat=
        g_eco=$(_kyroo_gen_pick "$gpu_steps" "$ceiling_gpu" "$min_gpu" 55) || g_eco=
        [ -n "$g_bal$g_bat$g_eco" ] || continue
        gpu_json="${gpu_json}${sep}{\"id\":\"$base\",\"name\":\"$name\",\"maxHz\":$hw_gpu,\"runtimeMaxHz\":$current_gpu,\"ceilingHz\":$ceiling_gpu,\"minHz\":$min_gpu,\"stepsHz\":$(_kyroo_gen_json_steps "$gpu_steps"),\"profiles\":{\"balanced\":${g_bal:-null},\"battery\":${g_bat:-null},\"eco\":${g_eco:-null}}}"
        sep=, gpu_count=$((gpu_count+1))
        [ "$base" = 13000000.mali ] && gpuset=1 && g_bal_13t=$g_bal g_bat_13t=$g_bat g_eco_13t=$g_eco
    done

    total_kib=$(awk '$1=="MemTotal:" && $2~/^[0-9]+$/ {print $2;exit}' "$(_kyroo_gen_path /proc/meminfo)" 2>/dev/null)
    _kyroo_gen_uint "$total_kib" && [ "${#total_kib}" -le 10 ] || total_kib=
    if [ -n "$total_kib" ]; then
        if [ "$total_kib" -le 8388608 ]; then class=up_to_8_gib zram=4
        else class=above_8_gib zram=8; fi
    else class=unknown zram=null; fi

    if [ "$custom_ok" = 1 ] && [ "$cpu_count" = 3 ] &&
       [ -n "$p0b" ] && [ -n "$p0t" ] && [ -n "$p0e" ] &&
       [ -n "$p4b" ] && [ -n "$p4t" ] && [ -n "$p4e" ] &&
       [ -n "$p7b" ] && [ -n "$p7t" ] && [ -n "$p7e" ] &&
       [ "$gpu_count" = 1 ] && [ -n "$gpuset" ] &&
       [ -n "$g_bal_13t" ] && [ -n "$g_bat_13t" ] && [ -n "$g_eco_13t" ]; then
        custom_bal="$p0b,$p4b,$p7b,$g_bal_13t"
        custom_bat="$p0t,$p4t,$p7t,$g_bat_13t"
        custom_eco="$p0e,$p4e,$p7e,$g_eco_13t"
        custom="{\"balanced\":\"$custom_bal\",\"battery\":\"$custom_bat\",\"eco\":\"$custom_eco\"}"
    else
        custom=null
    fi

    printf '{"schema":1,"ram":{"totalKiB":%s,"profileClass":"%s","zramGiB":%s},"topology":"%s","capacityLayout":"%s","cpu":[%s],"gpu":[%s],"customLimits":{"compatible":%s,"limits":%s}}\n' \
        "${total_kib:-null}" "$class" "$zram" "$topology" "$capacity_layout" "$cpu_json" "$gpu_json" \
        "$( [ "$custom" != null ] && printf true || printf false )" "$custom"
}

# Standalone hardware report for devices outside the 13T installer allowlist.
# No service, state directory, or root write access is required.
if [ "${0##*/}" = generate.sh ]; then
    [ "$#" = 0 ] || { [ "$#" = 1 ] && [ "$1" = -g ]; } || exit 2
    generate_profile
fi
