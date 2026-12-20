# Android GKI build targets

[English](#english) · [Bahasa Indonesia](#bahasa-indonesia) · [Target table](#build-targets)

## English

Use [Build Android GKI](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml) to build one of five presets with BakaSU and SUSFS. The default kernel is 6.12.38. For other versions, select the [custom workflow](https://github.com/femmynuppu/android-gki-build/actions/workflows/kernel-custom.yml). Each family workflow in the table below starts several builds.

The [shared workflow](.github/workflows/build.yml) uses Clang and `build.sh` for the Android 12 and 13 custom kernels. It uses Bazel and Kleaf for the newer custom targets. The independent [stock builder](docs/STOCK-GKI.md) uses its own manifest pins and build commands.

Open a [completed run](https://github.com/femmynuppu/android-gki-build/actions) to compare the requested settings with the compiled kernel. Download AnyKernel3 for the installer and Specifications for the English report. The 5.10, 5.15 and pinned 6.12.38 jobs also publish BuildEvidence after verification.

The [manual guide](docs/MANUAL-BUILD.md) covers prerequisites, output checks and the limits of QEMU testing. A successful build alone cannot confirm compatibility with a specific phone or ROM.

## Bahasa Indonesia

Pilih satu dari lima target di [Build Android GKI](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml). Target bawaannya adalah Android 16 dengan Linux 6.12.38. Untuk versi lain, pilih [workflow kustom](https://github.com/femmynuppu/android-gki-build/actions/workflows/kernel-custom.yml). Setiap workflow keluarga Android pada tabel menjalankan beberapa build.

Buka [hasil run](https://github.com/femmynuppu/android-gki-build/actions) untuk melihat opsi yang dipilih dan hasil kompilasi. Unduh AnyKernel3 untuk paket instalasi dan Specifications untuk laporan bahasa Inggris. Target 5.10, 5.15 dan profil terkunci 6.12.38 juga menghasilkan BuildEvidence setelah verifikasi.

Jika Anda memerlukan kernel AOSP standar, [panduan stock](docs/STOCK-GKI.md#apa-yang-dibangun) menjelaskan cara menjalankannya di Linux. Cocokkan KMI, ukuran halaman dan modul vendor sebelum mempertimbangkan instalasi.

## Build targets

| Android | Linux series | Custom build matrix | Stock CLI target |
| --- | --- | --- | --- |
| 12 | 5.10 | [Android 12 revisions](.github/workflows/kernel-a12-5-10.yml) | `android12-5.10` |
| 13 | 5.15 | [Android 13 revisions](.github/workflows/kernel-a13-5-15.yml) | `android13-5.15` |
| 14 | 6.1 | [Android 14 revisions](.github/workflows/kernel-a14-6-1.yml) | `android14-6.1` |
| 15 | 6.6 | [Android 15 revisions](.github/workflows/kernel-a15-6-6.yml) | `android15-6.6` |
| 16 | 6.12 | [Android 16 revisions](.github/workflows/kernel-a16-6-12.yml) | `android16-6.12` |

[Source history and licenses](docs/provenance.md)
