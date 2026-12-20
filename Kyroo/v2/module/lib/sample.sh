#!/system/bin/sh
# shellcheck shell=sh disable=SC2154,SC3043
# On HyperOS, join the built-in panel modeId to the corresponding fps.
# The render frame rate can be a fraction of the actual panel scan rate.
display_snapshot() {
    "$BB" timeout 2 dumpsys display 2>/dev/null | awk '
    # Use current display votes, never the historical vote log.
    /^  mVotesByDisplay:/ {votes=1; next}
    votes && /^  [^ ]/ {votes=0}
    votes && /^    -?[0-9]+:/ {internal=($1=="-1:" || $1=="0:"); next}
    votes && internal && /PRIORITY_(THERMAL_LIMIT_REFRESH_RATE|MIUI_REFRESH_RATE) ->/ {
        if (match($0,/mMaxRefreshRate=[0-9]+([.][0-9]+)?/)) {
            v=substr($0,RSTART,RLENGTH)
            sub(/^.*=/,"",v)
            if(v+0>0 && v+0<=240) {
                if (/PRIORITY_THERMAL/) thermal=int(v+0.5)
                else miui=int(v+0.5)
            }
        }
    }
    /DisplayDeviceInfo\{/ && /Built-in Screen|type INTERNAL/ && !done {
        if (!match($0, / modeId [0-9]+,/)) next
        id=substr($0,RSTART+8,RLENGTH-9)
        list=$0
        if (!sub(/^.*supportedModes \[/,"",list)) next
        pattern="[{}]id=" id ",[^}]*fps=[0-9.]+"
        if (match(list,pattern)) {
            rate=substr(list,RSTART,RLENGTH)
            sub(/^.*fps=/,"",rate)
            if (rate+0>0 && rate+0<=240) {panel=int(rate+0.5); done=1}
        }
    }
    /activeMode=\{id=[0-9]+,/ && !done {
        if (match($0,/activeMode=\{id=[0-9]+,[^}]*fps=[0-9.]+/)) {
            rate=substr($0,RSTART,RLENGTH)
            sub(/^.*fps=/,"",rate)
            if (rate+0>0 && rate+0<=240) {panel=int(rate+0.5); done=1}
        }
    }
    END { print (panel?panel:"null"), (thermal?thermal:"null"), (miui?miui:"null") }'
}

display_hz() {
    display_snapshot | awk '$1!="null"{print $1}'
}

# HyperOS may retain a stale active mode in DisplayManager while idle.
# Match only the current internal display, never its supported-mode list.
surface_hz() {
    "$BB" timeout 1 dumpsys SurfaceFlinger --displays 2>/dev/null | awk '
    /^Display / {internal=0}
    /connectionType=/ {internal=($1=="connectionType=Internal")}
    internal && /activeMode=[{]/ {
        if (match($0,/vsyncRate=[0-9]+([.][0-9]+)? Hz/)) {
            hz=substr($0,RSTART+10,RLENGTH-13)+0
            if(hz>=1 && hz<=240) {print int(hz+0.5); exit}
        }
    }'
}

# Read all thermal HAL diagnostics from the one captured dumpsys response.
# Read the explicit HAL readiness flag and only current HAL skin readings.
_kyroo_thermal_values() {
    local dump
    dump=$1
    printf '%s\n' "$dump" | awk '
    function value_for(line, key, part, pattern) {
        pattern=key "=[^,}[:space:]]+"
        if (!match(line, pattern)) return ""
        part=substr(line, RSTART, RLENGTH)
        sub("^" key "=", "", part)
        return part
    }
    BEGIN {
        severity="null"
        override="null"
        hal="null"
        skin_c="null"
        skin_status="null"
        current=0
        have_skin=0
    }
    /^Thermal Status: [0-6]$/ {
        severity=$3
    }
    /^[[:space:]]*IsStatusOverride: (true|false)$/ {
        override=$2
    }
    /^HAL Ready: (true|false)$/ {
        hal=$3
    }
    /^Thermal HAL Ready: (true|false)$/ {
        hal=$4
    }
    /Current temperatures from HAL:/ {
        current=1
        next
    }
    current && /^Current / {
        current=0
    }
    current && /Temperature\{/ {
        raw=value_for($0, "mValue")
        name=value_for($0, "mName")
        status=value_for($0, "mStatus")
        if (raw !~ /^-?[0-9]+([.][0-9]+)?$/ || raw+0 < -100 || raw+0 > 200) next
        if (name != "SKIN" || status !~ /^[0-6]$/ || hal == "false") next
        if (!have_skin || status+0 > skin_status+0 || (status+0 == skin_status+0 && raw+0 > skin_c+0)) {
            # Numeric formatting also removes leading zeroes before JSON output.
            skin_c=sprintf("%.3f", raw+0)
            skin_status=status
            have_skin=1
        }
    }
    END {
        if (!have_skin) {
            skin_c="null"
            skin_status="null"
        }
        print severity ";" hal ";" skin_c ";" skin_status ";" override
    }'
}

# Count only thermal-zone mode nodes that explicitly report enabled or
# disabled. SYSROOT points fixtures at a private tree during offline tests.
_kyroo_thermal_zone_counts() {
    local root file mode known enabled
    root=${SYSROOT:-}/sys/class/thermal
    known=0
    enabled=0
    for file in "$root"/thermal_zone*/mode; do
        [ -r "$file" ] || continue
        mode=
        IFS= read -r mode < "$file" || [ -n "$mode" ] || continue
        case "$mode" in
            enabled) known=$((known + 1)); enabled=$((enabled + 1)) ;;
            disabled) known=$((known + 1)) ;;
        esac
    done
    if [ "$known" = 0 ]; then
        printf 'null;null\n'
    else
        printf '%s;%s\n' "$enabled" "$known"
    fi
}

sample() {
    data=$("$MODDIR/bin/kyroo-metrics" "${2:-full}") || return 1
    [ -n "$data" ] || return 1
    panel=null thermal=null miui=null severity=null
    hal_ready=null skin_c=null skin_severity=null status_override=null
    display_manager=null surface=null zones_enabled=null zones_known=null
    if [ "$1" = panel ]; then
        if thermal_dump=$("$BB" timeout 1 dumpsys thermalservice 2>/dev/null); then
            thermal_values=$(_kyroo_thermal_values "$thermal_dump")
        else
            thermal_values='null;null;null;null;null'
        fi
        IFS=';' read -r severity hal_ready skin_c skin_severity status_override <<EOF
$thermal_values
EOF
        zones=$( _kyroo_thermal_zone_counts )
        IFS=';' read -r zones_enabled zones_known <<EOF
$zones
EOF
        snapshot=$(display_snapshot)
        read -r panel thermal miui <<EOF
$snapshot
EOF
        active=$(surface_hz)
        display_manager=$panel
        if [ -n "$active" ]; then surface=$active; panel=$active; fi
    fi
    tcp=''
    if [ -r "${SYSROOT:-}/proc/sys/net/ipv4/tcp_congestion_control" ]; then
        read -r tcp < "${SYSROOT:-}/proc/sys/net/ipv4/tcp_congestion_control" || tcp=''
        case "$tcp" in *[!a-zA-Z0-9_-]*) tcp='' ;; esac
    fi
    reason=unknown pressure=unknown
    if [ -f "$STATE/reason" ]; then read -r reason < "$STATE/reason" || :; fi
    if [ -f "$STATE/pressure" ]; then read -r pressure < "$STATE/pressure" || :; fi
    mode=unknown target=stock
    if [ -f "$STATE/effective" ]; then
        IFS=: read -r mode target < "$STATE/effective" || mode=unknown
    fi
    case "$target" in stock|60|90|120|144) ;; *) target=stock ;; esac
    case "$mode" in stock|battery|balanced|performance|eco|custom) ;; *) mode=unknown ;; esac
    case "$reason" in thermal|thermalUnknown|cooldown|rule|sleep|none) ;; *) reason=unknown ;; esac
    case "$pressure" in low|normal) ;; *) pressure=unknown ;; esac
    caps=null
    if [ "$mode" = custom ]; then
        caps='['
        sep=''
        for path in sys/devices/system/cpu/cpufreq/policy0/scaling_max_freq \
                    sys/devices/system/cpu/cpufreq/policy4/scaling_max_freq \
                    sys/devices/system/cpu/cpufreq/policy7/scaling_max_freq \
                    sys/class/devfreq/13000000.mali/max_freq; do
            value=''
            if [ -r "${SYSROOT:-}/$path" ]; then read -r value < "${SYSROOT:-}/$path" || value=''; fi
            case "$value" in ''|0*|*[!0-9]*) value=null ;; esac
            caps=$caps$sep$value
            sep=,
        done
        caps=$caps']'
    fi
    routing=idle alert=idle
    if [ -f "$STATE/routing" ]; then read -r routing < "$STATE/routing" || routing=idle; fi
    if [ -f "$STATE/care-alert" ]; then read -r alert < "$STATE/care-alert" || alert=idle; fi
    case "$routing" in active|waiting|unavailable) ;; *) routing=idle ;; esac
    case "$alert" in sent|failed) ;; *) alert=idle ;; esac
    printf '{"statusOverride":%s,"routing":"%s","alert":"%s","severity":%s,"halReady":%s,"skinC":%s,"skinSeverity":%s,"zonesEnabled":%s,"zonesKnown":%s,"caps":%s,"data":%s,"displayHz":%s,"displayManagerHz":%s,"surfaceHz":%s,"thermalHz":%s,"miuiHz":%s,"targetHz":"%s","reason":"%s","pressure":"%s","mode":"%s","tcp":"%s"}\n' \
        "${status_override:-null}" "$routing" "$alert" "${severity:-null}" "${hal_ready:-null}" "${skin_c:-null}" "${skin_severity:-null}" \
        "${zones_enabled:-null}" "${zones_known:-null}" "$caps" "$data" "${panel:-null}" \
        "${display_manager:-null}" "${surface:-null}" "${thermal:-null}" "${miui:-null}" \
        "$target" "$reason" "$pressure" "$mode" "$tcp"
}
