#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
SOURCE_ROOT=$(CDPATH='' cd -- "$SCRIPT_DIR/.." && pwd)
TMP=$(mktemp -d "${TMPDIR:-/tmp}/kyroo-perf.XXXXXX")
trap 'rm -rf "$TMP"' EXIT HUP INT TERM
BIN="$TMP/bin"
SYSROOT="$TMP/root"
STATE="$TMP/state"
mkdir -p "$BIN" "$STATE" \
    "$SYSROOT/sys/devices/system/cpu/cpufreq/policy0" \
    "$SYSROOT/sys/devices/system/cpu/cpufreq/policy4" \
    "$SYSROOT/sys/devices/system/cpu/cpufreq/policy7" \
    "$SYSROOT/sys/class/devfreq/13000000.mali" \
    "$SYSROOT/sys/class/power_supply/battery" \
    "$SYSROOT/sys/class/power_supply/usb" \
    "$SYSROOT/proc"

cat > "$BIN/settings" <<'EOF'
#!/bin/sh
set -eu
op=$1
namespace=$2
key=$3
store=${SETTINGS_STORE:?}
[ "$namespace" = system ] || exit 2
case "$op" in
    get)
        value=$(awk -F= -v k="$key" '$1 == k { sub(/^[^=]*=/, ""); print; found=1; exit } END { if (!found) exit 1 }' "$store" 2>/dev/null) || value=null
        printf '%s\n' "$value"
        ;;
    put)
        value=$4
        [ "${SETTINGS_REJECT:-}" != "$key:$value" ] || exit 1
        tmp="$store.$$"
        awk -F= -v k="$key" -v v="$value" 'BEGIN { found=0 } $1 == k { print k "=" v; found=1; next } { print } END { if (!found) print k "=" v }' "$store" > "$tmp"
        mv "$tmp" "$store"
        ;;
    delete)
        tmp="$store.$$"
        awk -F= -v k="$key" '$1 != k { print }' "$store" > "$tmp"
        mv "$tmp" "$store"
        ;;
    *) exit 2 ;;
esac
EOF
cat > "$BIN/dumpsys" <<'EOF'
#!/bin/sh
set -eu
case "${1:-}" in
    display) cat "${DUMPSYS_DISPLAY:?}" ;;
    activity) [ "${2:-}" = activities ] || exit 2; cat "${DUMPSYS_ACTIVITY:?}" ;;
    *) exit 2 ;;
esac
EOF
cat > "$BIN/timeout" <<'EOF'
#!/bin/sh
set -eu
shift
exec "$@"
EOF
chmod 0755 "$BIN/settings" "$BIN/dumpsys" "$BIN/timeout"

make_policy() {
    path="$SYSROOT/sys/devices/system/cpu/cpufreq/$1"
    printf '%s\n' "$2" > "$path/scaling_max_freq"
    printf '%s\n' "$3" > "$path/scaling_min_freq"
    printf '%s\n' "$4" > "$path/scaling_available_frequencies"
}
make_policy policy0 2000000 450000 '450000 1000000 1500000 2000000'
make_policy policy4 3000000 200000 '200000 500000 1000000 1500000 2000000 2500000 3000000'
make_policy policy7 3100000 500000 '500000 1000000 1500000 2000000 2600000 3100000'
GPU="$SYSROOT/sys/class/devfreq/13000000.mali"
printf '%s\n' Mali-G610 > "$GPU/name"
printf '%s\n' 950000000 > "$GPU/max_freq"
printf '%s\n' 219000000 > "$GPU/min_freq"
printf '%s\n' '219000000 350000000 500000000 650000000 800000000 950000000' > "$GPU/available_frequencies"
printf '%s\n' 1 > "$SYSROOT/sys/class/power_supply/usb/online"
printf '%s\n' Charging > "$SYSROOT/sys/class/power_supply/battery/status"
printf '%s\n' 'MemTotal: 800000 kB' 'MemAvailable: 200000 kB' > "$SYSROOT/proc/meminfo"
cat > "$TMP/display" <<'EOF'
mSupportedModes=[{id=1, fps=60.0, alternativeRefreshRates=[]}, {id=2, fps=90.0, alternativeRefreshRates=[]}, {id=3, fps=120.0, alternativeRefreshRates=[]}, {id=4, fps=143.9, alternativeRefreshRates=[]}]
EOF
cat > "$TMP/activity" <<'EOF'
mResumedActivity: ActivityRecord{abc u0 com.android.launcher/.Launcher t123}
EOF
printf '%s\n' 'peak_refresh_rate=120.0' 'min_refresh_rate=120.0' > "$TMP/settings.db"

export PATH="$BIN:$PATH" SYSROOT STATE
export SETTINGS_STORE="$TMP/settings.db" DUMPSYS_DISPLAY="$TMP/display" DUMPSYS_ACTIVITY="$TMP/activity"
. "$SOURCE_ROOT/module/lib/perf.sh"
. "$SOURCE_ROOT/module/lib/monitor.sh"

fail() { printf 'FAIL: %s\n' "$1" >&2; exit 1; }
assert_eq() { [ "$1" = "$2" ] || fail "$3 expected '$1', got '$2'"; }
setting() { settings get system "$1"; }
cpu_max() { cat "$SYSROOT/sys/devices/system/cpu/cpufreq/$1/scaling_max_freq"; }

assert_eq '{"hz":[60,90,120,144],"touch":false,"touchLabel":"Kontrol laju driver tidak terdeteksi","cpu":true,"gpu":true,"guard":true}' "$(perf_caps)" 'capability JSON'

PROFILE=balanced HZ=90 TOUCH=0 GUARD=1
perf_apply || fail 'balanced 90 Hz apply'
assert_eq 90.0 "$(setting peak_refresh_rate)" 'peak refresh set'
assert_eq 90.0 "$(setting min_refresh_rate)" 'minimum refresh set'
assert_eq 1500000 "$(cpu_max policy0)" 'policy0 discrete OPP cap'
assert_eq 2500000 "$(cpu_max policy4)" 'policy4 discrete OPP cap'
assert_eq 2600000 "$(cpu_max policy7)" 'policy7 discrete OPP cap'
assert_eq 800000000 "$(cat "$GPU/max_freq")" 'Mali discrete OPP cap'

PROFILE=performance HZ=144
perf_apply || fail 'performance profile restore'
assert_eq 144.0 "$(setting peak_refresh_rate)" 'peak 144 Hz set'
assert_eq 2000000 "$(cpu_max policy0)" 'performance restores policy0 stock cap'
assert_eq 3000000 "$(cpu_max policy4)" 'performance restores policy4 stock cap'
assert_eq 3100000 "$(cpu_max policy7)" 'performance restores policy7 stock cap'
assert_eq 950000000 "$(cat "$GPU/max_freq")" 'performance restores GPU stock cap'

PROFILE=balanced HZ=90 TOUCH=0 GUARD=1
perf_apply || fail 'balanced profile while charging'
perf_tick || fail 'charging does not trigger a power change'
assert_eq none "$(cat "$STATE/reason")" 'no charge trigger'
assert_eq normal "$(cat "$STATE/pressure")" 'normal memory pressure'
assert_eq 1500000 "$(cpu_max policy0)" 'manual CPU cap while charging'
assert_eq 800000000 "$(cat "$GPU/max_freq")" 'manual GPU cap while charging'

RULES=com.game.test:battery:inherit
printf '%s\n' Discharging > "$SYSROOT/sys/class/power_supply/battery/status"
cat > "$TMP/activity" <<'EOF'
topResumedActivity=ActivityRecord{def com.game.test/.MainActivity}
EOF
perf_tick || fail 'explicit app profile'
assert_eq rule "$(cat "$STATE/reason")" 'explicit app profile'
assert_eq 1000000 "$(cpu_max policy0)" 'manual app CPU cap'
printf '%s\n' 'MemTotal: 800000 kB' 'MemAvailable: 50000 kB' > "$SYSROOT/proc/meminfo"
perf_tick || fail 'low-memory pressure tick'
assert_eq low "$(cat "$STATE/pressure")" 'low-memory headroom'

cat > "$TMP/activity" <<'EOF'
mResumedActivity: ActivityRecord{ghi u0 com.android.launcher/.Launcher t124}
EOF
perf_tick || fail 'app exit tick'
assert_eq none "$(cat "$STATE/reason")" 'app profile cleared'
assert_eq 1500000 "$(cpu_max policy0)" 'profile restored after exit'
GUARD=0
perf_tick || fail 'guard disabled tick'
assert_eq unknown "$(cat "$STATE/pressure")" 'disabled guard status'

TOUCH=1
if perf_apply 2>"$TMP/touch-error"; then fail 'unsupported touch setting accepted'; fi
grep -q 'TOUCH=1 ditolak' "$TMP/touch-error" || fail 'touch rejection reason missing'
assert_eq 1500000 "$(cpu_max policy0)" 'touch rejection has no side effect'

cat > "$TMP/display" <<'EOF'
mSupportedModes=[{id=1, fps=60.0}, {id=2, fps=120.0}]
EOF
before_rejection=$(setting peak_refresh_rate)
TOUCH=0 HZ=90 PROFILE=battery
if perf_apply 2>"$TMP/hz-error"; then fail 'unsupported refresh rate accepted'; fi
grep -q 'tidak didukung' "$TMP/hz-error" || fail 'refresh rejection reason missing'
assert_eq "$before_rejection" "$(setting peak_refresh_rate)" 'unsupported refresh has no display side effect'
assert_eq 1500000 "$(cpu_max policy0)" 'unsupported refresh has no CPU side effect'

cat > "$TMP/display" <<'EOF'
mSupportedModes=[{id=1, fps=60.0}, {id=2, fps=90.0}, {id=3, fps=120.0}]
EOF
export SETTINGS_REJECT=peak_refresh_rate:60.0
HZ=60 PROFILE=battery
if perf_apply >/dev/null 2>&1; then fail 'failed settings write accepted'; fi
unset SETTINGS_REJECT
assert_eq 120.0 "$(setting peak_refresh_rate)" 'failed display write rolls peak back'
assert_eq 120.0 "$(setting min_refresh_rate)" 'failed display write rolls minimum back'
assert_eq 2000000 "$(cpu_max policy0)" 'failed display write leaves CPU unchanged'

perf_restore || fail 'restore original baseline'
assert_eq 120.0 "$(setting peak_refresh_rate)" 'explicit refresh restore'
assert_eq 2000000 "$(cpu_max policy0)" 'explicit CPU restore'
assert_eq 950000000 "$(cat "$GPU/max_freq")" 'explicit GPU restore'
printf '%s\n' 'PASS: Kyroo performance controls and monitor fixtures'
