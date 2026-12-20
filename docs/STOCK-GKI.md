# Build a stock Android GKI on Linux

![Stock GKI build from AOSP checkout to the local output bundle](../assets/stock-build-flow.svg)

[English](#what-this-builds) · [Bahasa Indonesia](#apa-yang-dibangun)

## What this builds

Run [gki.py](../gki.py) on Linux to build a stock ARM64 Generic Kernel Image
from Android's public kernel sources. When two images differ, compare the
resolved manifests first. For a BakaSU and SUSFS installer, use the
[GitHub Actions guide](MANUAL-BUILD.md).

| Android | Kernel | Architecture | AOSP manifest | Tool |
| --- | --- | --- | --- | --- |
| 12 | 5.10 | ARM64 | [common-android12-5.10](https://android.googlesource.com/kernel/manifest/+/d49bde80eee9eaa27ad83e92a36d27cf08dcfa17/default.xml) | `build.sh` with the stock GKI config |
| 13 | 5.15 | ARM64 | [common-android13-5.15](https://android.googlesource.com/kernel/manifest/+/85294008d635da40e774c362a9e5d16a1b21e8fd/default.xml) | Kleaf |
| 14 | 6.1 | ARM64 | [common-android14-6.1](https://android.googlesource.com/kernel/manifest/+/044de8a1852fcf7cba788c633baf538e440f4f82/default.xml) | Kleaf |
| 15 | 6.6 | ARM64 | [common-android15-6.6](https://android.googlesource.com/kernel/manifest/+/1863b57ae47bf254a3a08d21ba6c8c2ac13ff239/default.xml) | Kleaf |
| 16 | 6.12 | ARM64 | [common-android16-6.12](https://android.googlesource.com/kernel/manifest/+/1e6983be370c1baf010f37ca80f93abb419ebc39/default.xml) | Kleaf (default) |

These targets select source trees. The stock tests use fixtures and cannot
establish device compatibility. The build produces a raw kernel Image.
Packaging a boot image requires a separate step.

### Preview without downloading any source

Run these commands from the project root with Python 3.10 or later.

```sh
python3 -B gki.py plan --target android16-6.12
python3 -B -m unittest discover -s tests -v
```

The plan prints the Repo and Kleaf commands. The tests simulate external tools
and exercise the output checks, including failures. Neither command starts a build.

### Run a build

Use an isolated x86-64 Linux host with a current [Android Repo launcher](https://source.android.com/docs/setup/start/requirements#installing-repo),
Git configured for noninteractive use, Python 3.10+, GNU coreutils, typical
AOSP kernel build prerequisites, and network access to AOSP. The build crosses
from x86-64 to ARM64 using the toolchain in the manifest. Reserve a large
local volume. The script refuses to start below **80 GiB free** on the
output volume. This is a project guardrail, not an AOSP minimum or an
assurance that every build will fit. Plan extra space for host caches.
The `check` command reports the host, required commands and free disk space
without downloading anything.

```sh
python3 -B gki.py check --output gki-output
python3 -B gki.py build --target android16-6.12 --output gki-output
(cd gki-output && sha256sum --check SHA256SUMS)
```

Choose a fresh output path under an existing directory. The script uses a
temporary source tree beside it and discards that tree on normal exit.
It never reuses an existing output bundle. Each run downloads a fresh checkout.

### Validate on GitHub Actions

The [stock plan workflow](../.github/workflows/gki.yml) on `main` checks fixtures and
prints the five plans on a standard hosted runner, with a five-minute limit.
It does not sync, compile or publish artifacts. It stays off unless a maintainer
sets the repository variable `ENABLE_PLAN_CI` to `true` and confirms a manual
run. No push, schedule or pull request triggers it, and it needs no runner
registration or stored secret. Run the full stock build on a Linux host
with enough free space. The custom kernel workflow runs separately.

### Read the output

| File | What to check |
| --- | --- |
| `Image` | The script checks the uncompressed ARM64 kernel header. Device compatibility requires separate testing. |
| `resolved.xml` | Per-project Git revisions exported with `repo manifest -r`. |
| `build.json` | Manifest commit, kernel/common commit, architecture and build label. |
| `SHA256SUMS` | Check these digests to detect changes to the three output files. |

The **manifest repository** is pinned. Some component revisions in that manifest
are moving branches. Consecutive builds can therefore differ; keep the resolved
manifest alongside each image. The build exports only the four files above.

## Apa yang dibangun

Proyek ini menyiapkan build GKI standar ARM64 untuk Android 12 sampai 16.
Android 12 memakai build script bawaan AOSP; target lain memakai Kleaf.
Setiap hasil build disertai catatan revisi kode sumber. Kalau dua hasil build
berbeda, lihat dulu apa yang berubah di `resolved.xml`.

Lima target tercantum dalam tabel di atas. Tes awal memakai data simulasi,
jadi belum membuktikan
bahwa kompilasi penuh berhasil atau kernel bisa dipakai di perangkat tertentu.
Berkas `Image` bukan paket instalasi dan bukan `boot.img`.

### Cek sebelum build

Jalankan dua perintah ini dari folder proyek dengan Python 3.10 atau lebih baru.
Keduanya bisa dijalankan tanpa mengunduh source kernel.

```sh
python3 -B gki.py plan --target android16-6.12
python3 -B -m unittest discover -s tests -v
```

### Build di Linux

Gunakan mesin Linux x86-64 khusus dengan Repo versi terkini, Git yang sudah
dikonfigurasi, Python, GNU coreutils, dependensi build kernel AOSP dan akses
ke server AOSP. Skrip mensyaratkan ruang kosong minimal 80 GiB di volume
tujuan. Itu batas awal proyek ini, bukan jaminan ruangnya cukup. Sediakan
ruang tambahan untuk cache. Jalankan `check` untuk mengecek host, perintah
yang dibutuhkan, dan ruang kosong tanpa mengunduh source.

```sh
python3 -B gki.py check --output gki-output
python3 -B gki.py build --target android16-6.12 --output gki-output
(cd gki-output && sha256sum --check SHA256SUMS)
```

Pakai nama folder keluaran yang belum ada. Setiap kali dijalankan, skrip
mengunduh source baru, membangun kernel di folder sementara, lalu menyimpan
hasil yang lolos pemeriksaan. Folder sementara dibersihkan saat proses
berakhir normal.

Workflow stock di GitHub Actions memeriksa fixture dan menampilkan rencana build.
Cek itu tidak mengompilasi kernel atau membuat artefak. Cek baru bisa berjalan
jika maintainer mengaktifkan variabel repo `ENABLE_PLAN_CI` lalu menjalankannya
secara manual dari `main`. Jalankan build stock penuh di mesin Linux sendiri.
Untuk paket AnyKernel3, ikuti [panduan build kustom](MANUAL-BUILD.md).

Simpan `Image`, `resolved.xml`, `build.json` dan `SHA256SUMS` bersama-sama.
Commit manifest utama dikunci, tetapi sebagian komponen masih mengikuti
cabang yang bisa berubah. Gunakan `build.json` untuk melihat commit kernel
dan `resolved.xml` untuk memeriksa revisi setiap komponen. Checksum hanya
memeriksa keutuhan berkas, bukan kecocokan kernel dengan ponsel.

## Sources and scope

The stock builder fetches AOSP sources at build time. The
[provenance notes](provenance.md) explain how the stock and custom build
histories fit together.

- [AOSP kernel build guide](https://source.android.com/docs/setup/build/building-kernels)
- [Android 16 kernel build definitions](https://android.googlesource.com/kernel/common/+/refs/heads/android16-6.12/BUILD.bazel)
- [ARM64 Linux image header](https://docs.kernel.org/arch/arm64/booting.html)
- [GitHub self-hosted runners](https://docs.github.com/en/actions/concepts/runners/self-hosted-runners)
