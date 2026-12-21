# Android GKI build targets

[English](#english) · [Bahasa Indonesia](#bahasa-indonesia) · [Target table](#build-targets)

## English

Pick a [Google source](https://femmynuppu.github.io/android-gki-build/#targets) by branch, Linux release and source month. A monthly Google branch can keep the previous month’s sublevel. Use the complete code when specifying an exact source. The [catalog workflow](https://github.com/femmynuppu/android-gki-build/actions/workflows/build-catalog.yml) supports single and batch runs.

The report records the actual kernel release, page size, commit and compiled options. Confirm vendor modules and KMI separately. For unmodified AOSP sources, see the [stock build guide](docs/STOCK-GKI.md).

## Bahasa Indonesia

Pilih [cabang dan bulan rilis Google](https://femmynuppu.github.io/android-gki-build/#targets) yang sesuai dengan kernel bawaan perangkat. Misalnya, nomor versi 5.10.43 muncul pada beberapa bulan. Gunakan kode lengkap seperti `android12-5.10@2021-09` kalau ingin membangun dari satu sumber tertentu.

Di [GitHub Actions](https://github.com/femmynuppu/android-gki-build/actions/workflows/build-catalog.yml), pilih `plan` untuk melihat daftar target atau `build` untuk memulai kompilasi. Pilih fitur yang dibutuhkan. Periksa konfigurasi akhir di laporan **Specifications** dan unduh ZIP **AnyKernel3** untuk paket instalasinya.

Cocokkan versi KMI, ukuran halaman memori dan modul vendor sebelum memasang kernel. Simpan boot image asli agar bisa kembali ke versi bawaan. Panduan [build AOSP standar](docs/STOCK-GKI.md#apa-yang-dibangun) menjelaskan cara membangun kernel tanpa modifikasi di Linux.

## Build targets

| Linux | Google kernel branch | Example code | Stock builder |
| --- | --- | --- | --- |
| 5.10 | android12-5.10 | `android12-5.10@2025-09` | android12-5.10 |
| 5.10 | android13-5.10 | `android13-5.10@lts` | Catalog only |
| 5.15 | android13-5.15 | `android13-5.15@2025-12` | android13-5.15 |
| 5.15 | android14-5.15 | `android14-5.15@lts` | Catalog only |
| 6.1 | android14-6.1 | `android14-6.1@2025-09` | android14-6.1 |
| 6.6 | android15-6.6 | `android15-6.6@2026-01` | android15-6.6 |
| 6.12 | android16-6.12 | `android16-6.12@2026-09` | android16-6.12 |

[Google’s Android common kernels](https://source.android.com/docs/core/architecture/kernel/android-common) · [Manual commands](docs/MANUAL-BUILD.md) · [Source history and licenses](docs/provenance.md)
