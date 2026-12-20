# Build ulang KYRO Alpha 11

Panduan ini berlaku untuk `KYRO-13T-v2.0.0-alpha.11-source.zip`. Simpan ZIP dan file `.sha256` pendampingnya dalam satu folder. Setelah ekstraksi, jalankan perintah build dari folder `KYRO-13T-v2.0.0-alpha.11-source`.

Gunakan ZIP source untuk meninjau dan mengubah kode. KernelSU Manager membutuhkan paket instalasi `KYRO-13T-v2.0.0-alpha.11.zip`. Kamu bisa membuatnya dari arsip ini atau memakai paket rilis yang tersedia terpisah.

## Periksa arsip

Pastikan checksum arsip source cocok dengan file pendampingnya sebelum diekstrak.

```sh
shasum -a 256 -c KYRO-13T-v2.0.0-alpha.11-source.zip.sha256
unzip KYRO-13T-v2.0.0-alpha.11-source.zip
cd KYRO-13T-v2.0.0-alpha.11-source
shasum -a 256 -c SOURCE-MANIFEST.sha256
```

Mulai dari folder yang berisi arsip. Perintah ini memakai `shasum` di macOS. Di Linux, kamu juga bisa mengganti `shasum -a 256` dengan `sha256sum`. Periksa manifest sebelum mengubah berkas.

## Buat ulang ZIP KernelSU dari berkas yang disertakan

Source menyertakan `module/webroot/app.js` dan biner Rust ARM64 yang digunakan Alpha 11. Dengan Python 3, ZIP dapat dibuat tanpa memasang Rust atau Node terlebih dahulu.

```sh
python3 package.py
```

Skrip memeriksa isi paket dan format biner, lalu menetapkan izin berkas di dalam ZIP. Hasilnya ditulis ke `release/KYRO-13T-v2.0.0-alpha.11.zip` beserta file `.sha256`. Cocokkan SHA-256 yang muncul dengan nilai paket Alpha 11 hasil pengemasan lokal.

```text
8ee0e57ba272fe27834a51e35a959fba9960efe154406299e9c10eecc55ded31
```

## Bangun JavaScript dan pembaca ARM64 dari source

Siapkan Python 3, Node.js dan npm, Rust serta Cargo, target Rust `aarch64-unknown-linux-musl`, `rustfmt`, linker `rust-lld` bawaan Rust, dan utilitas `file`. Source Rust tidak memakai crate eksternal. `metrics/Cargo.lock` disertakan.

Pasang target Rust dan alat format jika belum tersedia.

```sh
rustup target add aarch64-unknown-linux-musl
rustup component add rustfmt
```

Pasang TypeScript dan Playwright di direktori sementara agar dependensi pengujian tidak masuk ke arsip source.

```sh
TOOLS_DIR="$(mktemp -d)"
npm install --prefix "$TOOLS_DIR" --no-save --package-lock=false typescript@5.9.3 playwright@1.66.0
"$TOOLS_DIR/node_modules/.bin/playwright" install chromium
export PATH="$TOOLS_DIR/node_modules/.bin:$PATH"
export NODE_PATH="$TOOLS_DIR/node_modules${NODE_PATH:+:$NODE_PATH}"
```

Bangun kedua artefak turunan lalu kemas paket.

```sh
tsc -p ui
cargo fmt --check --manifest-path metrics/Cargo.toml
cargo test --locked --offline --manifest-path metrics/Cargo.toml
sh metrics/build.sh
python3 package.py
(cd release && shasum -a 256 -c KYRO-13T-v2.0.0-alpha.11.zip.sha256)
```

`tsc` memperbarui `module/webroot/app.js`. `metrics/build.sh` membangun dan menyalin biner statis AArch64 ke `module/bin/kyroo-metrics`. Target build tetap ARM64 meskipun komputer pembangun memakai arsitektur lain.

## Jalankan pengujian

Perintah berikut menjalankan fixture modul, pengujian telemetri dan UI browser. Pengujian ini tidak memasang modul pada ponsel.

```sh
sh tests/perf-engine.sh
sh tests/memory_test.sh
python3 tests/thermal9.py
python3 tests/heat10.py
python3 tests/integration.py
python3 tests/backup8.py
python3 tests/generate8.py
python3 tests/options8.py
python3 tests/render8.py
node tests/web.cjs
```

Untuk memeriksa skrip shell secara terpisah, jalankan `shellcheck -s sh module/*.sh module/lib/*.sh`.

## Buat ulang ZIP source

Untuk membuat arsip sumber baru, jalankan perintah ini dari folder utama hasil ekstraksi. Jika kamu mengubah berkas runtime, buat ulang ZIP modul terlebih dahulu. Skrip memeriksa kecocokan isi modul dengan ZIP yang ada di `release/`. Jika menambahkan berkas baru, perbarui daftar berkas di `package.py` untuk komponen modul atau `source_archive.py` untuk berkas khusus pengembangan.

```sh
python3 source_archive.py
(cd release && shasum -a 256 -c KYRO-13T-v2.0.0-alpha.11-source.zip.sha256)
```

## Mencocokkan hasil build

`package.py` menetapkan urutan berkas, waktu ZIP, izin, dan tingkat kompresi. Dua build dengan isi runtime yang sama dan versi zlib yang sama menghasilkan ZIP yang sama. Versi zlib berbeda dapat menghasilkan aliran kompresi dan hash ZIP yang berbeda. Hash juga berubah bila `app.js` atau biner Rust berubah. Hasil Rust dapat berbeda antarversi compiler atau linker. Bandingkan keluaran JavaScript dan biner Rust dengan berkas asli untuk melacak perbedaan.

Pengujian Alpha 11 memakai TypeScript 5.9.3, Playwright, Chromium dan ShellCheck 0.12.0. Biner ARM64 dan kode Rust tidak berubah sejak Alpha 8. Untuk mengompilasinya dari awal, rilis sebelumnya memakai rustc dan Cargo 1.100.1. Cocokkan biner dengan [checksum pembaca sensor](metrics/README.md). Jika hanya ingin mengemas ulang, cukup jalankan `python3 package.py`.

Lihat [catatan rilis](ALPHA11.md) dan [audit arsitektur](ARSITEKTUR-KYRO.md).
