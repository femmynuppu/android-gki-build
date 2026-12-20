#!/bin/sh
# Build the dependency-free helper for KernelSU on ARM64 Linux.
# This is a host-side build script; the helper itself never starts a shell.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
TARGET=${RUST_TARGET:-aarch64-unknown-linux-musl}
OUT=${KYROO_METRICS_OUT:-"$ROOT/../module/bin/kyroo-metrics"}

command -v cargo >/dev/null 2>&1 || { echo "cargo is required" >&2; exit 1; }
command -v rustc >/dev/null 2>&1 || { echo "rustc is required" >&2; exit 1; }

case "$TARGET" in
    aarch64-unknown-linux-musl) ;;
    *) echo "unsupported target: $TARGET" >&2; exit 2 ;;
esac

SYSROOT=$(rustc --print sysroot)
HOST=$(rustc -vV | sed -n 's/^host: //p')
LINKER="$SYSROOT/lib/rustlib/$HOST/bin/rust-lld"
[ -x "$LINKER" ] || {
    echo "rust-lld not found at $LINKER; install the Rust toolchain or set up a target linker" >&2
    exit 1
}

mkdir -p "$(dirname -- "$OUT")"
CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER="$LINKER" \
RUSTFLAGS="${RUSTFLAGS:-} -C link-self-contained=yes -C target-feature=+crt-static" \
cargo build --manifest-path "$ROOT/Cargo.toml" --release --target "$TARGET"

cp "$ROOT/target/$TARGET/release/kyroo-metrics" "$OUT"
chmod 0755 "$OUT"
FILE_INFO=$(file "$OUT")
printf '%s\n' "$FILE_INFO"
case "$FILE_INFO" in
    *'ARM aarch64'*'statically linked'*) ;;
    *) echo "unexpected helper format; expected static AArch64 ELF" >&2; exit 1 ;;
esac
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$OUT"
else
    shasum -a 256 "$OUT"
fi
