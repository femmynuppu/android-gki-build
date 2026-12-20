#!/bin/sh
# shellcheck disable=SC1091,SC2034
set -eu

SCRIPT_DIR=$(CDPATH=; cd -- "$(dirname -- "$0")" && pwd)
LIB="$SCRIPT_DIR/../module/lib/memory.sh"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/kyroo-memory-test.XXXXXX")
trap 'rm -rf "$TMP"' EXIT HUP INT TERM

BIN="$TMP/bin"
ROOT="$TMP/root"
SYSROOT="$ROOT/fs"
STATE="$ROOT/state"
TEST_LOG="$ROOT/tools.log"
mkdir -p "$BIN"

cat > "$BIN/stat" <<'EOF'
#!/bin/sh
printf 'fc:0\n'
EOF
cat > "$BIN/mkswap" <<'EOF'
#!/bin/sh
printf 'mkswap %s\n' "$1" >> "$TEST_LOG"
exit "${MKSWAP_FAIL:-0}"
EOF
cat > "$BIN/swapon" <<'EOF'
#!/bin/sh
printf 'swapon %s\n' "$1" >> "$TEST_LOG"
[ "${SWAPON_FAIL:-0}" = 0 ] || exit 1
printf '%s\tpartition\t8388608\t100\t-2\n' "$1" >> "$SYSROOT/proc/swaps"
EOF
cat > "$BIN/taskset" <<'EOF'
#!/bin/sh
if [ "$1" = '-c' ]; then
    [ "${TASKSET_LIST_FAIL:-0}" = 0 ] || exit 1
    shift
    printf 'taskset-list %s\n' "$1" >> "$TEST_LOG"
    shift
else
    [ "${TASKSET_MASK_FAIL:-0}" = 0 ] || exit 1
    case "$1" in *[!0-9a-f]*|'') exit 1 ;; esac
    printf 'taskset-mask %s\n' "$1" >> "$TEST_LOG"
    shift
fi
exec "$@"
EOF
chmod +x "$BIN/stat" "$BIN/mkswap" "$BIN/swapon" "$BIN/taskset"
PATH="$BIN:$PATH"
export PATH SYSROOT STATE TEST_LOG
MODDIR="$ROOT/module"
export MODDIR

fail() {
    printf 'FAIL: %s\n' "$1" >&2
    exit 1
}

assert_eq() {
    [ "$1" = "$2" ] || fail "$3 (got '$1', expected '$2')"
}

setup_fixture() {
    rm -rf "$ROOT"
    mkdir -p "$SYSROOT/sys/block/zram0" "$SYSROOT/dev/block" \
        "$SYSROOT/proc/sys/net/ipv4" "$SYSROOT/sys/devices/system/cpu/cpufreq/policy0" \
        "$SYSROOT/sys/devices/system/cpu/cpufreq/policy4" "$STATE" "$BIN"
    : > "$SYSROOT/dev/block/zram0"
    printf '252:0\n' > "$SYSROOT/sys/block/zram0/dev"
    printf 'MAJOR=252\nMINOR=0\nDEVNAME=zram0\nDEVTYPE=disk\n' > "$SYSROOT/sys/block/zram0/uevent"
    printf '[zstd] lz4 lz4k\n' > "$SYSROOT/sys/block/zram0/comp_algorithm"
    printf '25769803776\n' > "$SYSROOT/sys/block/zram0/disksize"
    : > "$SYSROOT/sys/block/zram0/reset"
    printf 'Filename\tType\tSize\tUsed\tPriority\n' > "$SYSROOT/proc/swaps"
    : > "$SYSROOT/proc/mounts"
    printf 'reno cubic bbr\n' > "$SYSROOT/proc/sys/net/ipv4/tcp_available_congestion_control"
    printf 'cubic\n' > "$SYSROOT/proc/sys/net/ipv4/tcp_congestion_control"
    printf '1800000\n' > "$SYSROOT/sys/devices/system/cpu/cpufreq/policy0/cpuinfo_max_freq"
    printf '0-3\n' > "$SYSROOT/sys/devices/system/cpu/cpufreq/policy0/related_cpus"
    printf '3500000\n' > "$SYSROOT/sys/devices/system/cpu/cpufreq/policy4/cpuinfo_max_freq"
    printf '4-7\n' > "$SYSROOT/sys/devices/system/cpu/cpufreq/policy4/related_cpus"
    : > "$TEST_LOG"
    unset SWAPON_FAIL MKSWAP_FAIL TASKSET_LIST_FAIL TASKSET_MASK_FAIL
    SIZE=8 ALGO=auto BBR=1
}

# shellcheck source=../module/lib/memory.sh
. "$LIB"

setup_fixture
# Android / often contains d. Without noglob, [zstd] expands to d.
cd "$TMP"
touch d
caps=$(memory_caps)
case "$caps" in
    *'"algos":["zstd","lz4","lz4k"]'*) ;;
    *) fail "memory_caps algorithms malformed: $caps" ;;
esac
case "$caps" in
    *'"preferred":"lz4k"'*'"little":"0-3"'*'"bbr":true'*'"tcp":"cubic"'*'"activeAlgo":"zstd"'*'"activeKiB":0'*'"diskKiB":25165824'*) ;;
    *) fail "memory_caps values malformed: $caps" ;;
esac

memory_apply || fail 'memory_apply should configure an inactive fixture'
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '8589934592' 'apply ZRAM size'
assert_eq "$(cat "$SYSROOT/sys/block/zram0/comp_algorithm")" 'lz4k' 'apply preferred algorithm'
case "$(cat "$TEST_LOG")" in
    *mkswap*swapon*) ;;
    *) fail 'apply must invoke mkswap and swapon in order' ;;
esac
case "$(cat "$TEST_LOG")" in *'taskset-list 0-3'*) ;; *) fail 'setup work must use validated little-core affinity' ;; esac

caps=$(memory_caps)
case "$caps" in *'"activeKiB":8388608'*'"diskKiB":8388608'*) ;; *) fail "active KiB data missing: $caps" ;; esac
: > "$SYSROOT/dev/zram0"
printf 'Filename\tType\tSize\tUsed\tPriority\n/dev/zram0\tpartition\t8388608\t100\t-2\n' > "$SYSROOT/proc/swaps"
caps=$(memory_caps)
case "$caps" in *'"activeKiB":8388608'*) ;; *) fail "zram alias was not matched by device identity: $caps" ;; esac
SIZE=12
if memory_apply 2>/dev/null; then fail 'active ZRAM resize must be rejected'; fi
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '8589934592' 'active resize must leave size unchanged'
if memory_restore 2>/dev/null; then fail 'restore must not deactivate active swap'; fi

printf 'Filename\tType\tSize\tUsed\tPriority\n' > "$SYSROOT/proc/swaps"
memory_restore || fail 'memory_restore should restore after swap becomes inactive'
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '25769803776' 'restore old ZRAM size'
assert_eq "$(cat "$SYSROOT/sys/block/zram0/comp_algorithm")" 'zstd' 'restore old compressor'

BBR=1
tcp_apply || fail 'tcp_apply should enable supported BBR'
assert_eq "$(cat "$SYSROOT/proc/sys/net/ipv4/tcp_congestion_control")" 'bbr' 'apply BBR'
tcp_restore || fail 'tcp_restore should restore prior congestion control'
assert_eq "$(cat "$SYSROOT/proc/sys/net/ipv4/tcp_congestion_control")" 'cubic' 'restore prior TCP algorithm'

setup_fixture
TASKSET_LIST_FAIL=1
export TASKSET_LIST_FAIL
caps=$(memory_caps)
case "$caps" in *'"little":"0-3"'*) ;; *) fail "hex-mask taskset fallback was not detected: $caps" ;; esac
memory_apply || fail 'hex-mask taskset fallback should still apply'
case "$(cat "$TEST_LOG")" in *'taskset-mask f'*) ;; *) fail 'setup work must use validated hexadecimal affinity fallback' ;; esac

setup_fixture
TASKSET_LIST_FAIL=1
TASKSET_MASK_FAIL=1
export TASKSET_LIST_FAIL TASKSET_MASK_FAIL
caps=$(memory_caps)
case "$caps" in *'"little":""'*) ;; *) fail "unsupported taskset format must clear little status: $caps" ;; esac
memory_apply || fail 'unavailable affinity must not block safe ZRAM setup'
case "$(cat "$TEST_LOG")" in *taskset-list*|*taskset-mask*) fail 'setup must not claim or use unsupported affinity' ;; esac

setup_fixture
rm -rf "$SYSROOT/sys/block/zram0"
rm -f "$SYSROOT/dev/block/zram0"
caps=$(memory_caps)
case "$caps" in *'"algos":[]'*'"bbr":true'*'"tcp":"cubic"'*) ;; *) fail "BBR detection must work without ZRAM: $caps" ;; esac

setup_fixture
ALGO=lz4hc
if memory_apply 2>/dev/null; then fail 'unsupported compressor must be rejected'; fi
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '25769803776' 'unsupported algorithm must not mutate size'

setup_fixture
SWAPON_FAIL=1
export SWAPON_FAIL
if memory_apply 2>/dev/null; then fail 'failed swapon must report failure'; fi
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '25769803776' 'failed activation must restore old size'
assert_eq "$(cat "$SYSROOT/sys/block/zram0/comp_algorithm")" 'zstd' 'failed activation must restore old algorithm'

setup_fixture
printf '/swapfile\tfile\t1024\t0\t-2\n' >> "$SYSROOT/proc/swaps"
if memory_apply 2>/dev/null; then fail 'ambiguous active swap must be rejected'; fi
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '25769803776' 'ambiguous swap must not mutate size'

setup_fixture
printf '/dev/block/zram0 /data ext4 rw 0 0\n' > "$SYSROOT/proc/mounts"
if memory_apply 2>/dev/null; then fail 'mounted ZRAM must be rejected'; fi
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '25769803776' 'mounted ZRAM must not be reformatted'

setup_fixture
: > "$SYSROOT/proc/swaps"
if memory_apply 2>/dev/null; then fail 'missing header must not permit activation'; fi
assert_eq "$(cat "$SYSROOT/sys/block/zram0/disksize")" '25769803776' 'unreadable swap state must not mutate size'
printf 'PASS: memory ZRAM/TCP offline fixtures\n'
