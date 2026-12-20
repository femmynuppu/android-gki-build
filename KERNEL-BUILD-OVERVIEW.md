# Android GKI kernel builds

[English](#english) | [Bahasa Indonesia](#bahasa-indonesia) | [Build targets / Target build](#build-targets)

## English

This fork of [ReSukiSU-GKI](https://github.com/ReSukiSU-GKI/GKI_KernelSU_SUSFS) builds Android's Generic Kernel Image (GKI) for ARM64 with GitHub Actions. Each preset targets a specific Android and Linux kernel pair. The project also has a [custom workflow](.github/workflows/kernel-custom.yml) for choosing an Android version, kernel series, and sublevel.

For a single Android 16 build with the full 6.12.38 KMI Bypass profile, follow the [manual build guide](docs/MANUAL-BUILD.md).

### How the build is organized

- **Presets.** Five workflows cover the pairings in the [build table](#build-targets). Follow the workflow links to check the revisions listed for each target.
- **Shared build.** The presets use the same [build workflow](.github/workflows/build.yml). The Android 12 and 13 paths use Clang and `build.sh`; the newer paths use Bazel/Kleaf.
- **Outputs.** Successful jobs upload an AnyKernel3 package to the run's artifacts. Each kernel job publishes English build specifications in the run summary. The Linux 5.10, 5.15 and pinned Android 16 6.12.38 targets also produce BuildEvidence archives when verification succeeds. A GitHub Release is separate from the artifacts attached to a run.
- **Logs and artifacts.** Open [Actions](https://github.com/femmynuppu/GKI_KernelSU_SUSFS/actions) and select the workflow run for your target. Check which revision the run used, open the job log if a step failed, and look under Artifacts on the run summary for any published files.

These are build targets, not a list of supported phones. A successful CI build does not mean the image was tested on your device or ROM. Check the exact device, software build, and kernel requirements before using an artifact.

## Bahasa Indonesia

Untuk satu build Android 16 dengan profil lengkap KMI Bypass 6.12.38, ikuti [panduan build manual](docs/MANUAL-BUILD.md). Setiap job kernel menyajikan spesifikasi berbahasa Inggris di halaman ringkasan run.

Fork dari [ReSukiSU-GKI](https://github.com/ReSukiSU-GKI/GKI_KernelSU_SUSFS) ini memakai GitHub Actions untuk mengompilasi Generic Kernel Image (GKI) Android untuk arsitektur ARM64. Setiap preset memasangkan satu versi Android dengan satu seri kernel Linux. Ada juga [workflow kustom](.github/workflows/kernel-custom.yml) untuk memilih versi Android, seri kernel, dan sublevel.

### Alur build

- **Preset.** Ada lima workflow sesuai pasangan di [tabel target](#build-targets). Buka tautan workflow untuk melihat revisi kernel yang tercantum pada tiap target.
- **Proses build.** Semua preset memakai [workflow build yang sama](.github/workflows/build.yml). Android 12 dan 13 memakai Clang dan `build.sh`. Versi yang lebih baru memakai Bazel/Kleaf.
- **Hasil.** Job yang berhasil mengunggah paket AnyKernel3 ke artefak run. Target Linux 5.10, 5.15 dan profil terkunci 6.12.38 juga mengunggah arsip BuildEvidence setelah verifikasi berhasil. GitHub Release terpisah dari artefak yang terlampir pada run.
- **Log dan artefak.** Buka [Actions](https://github.com/femmynuppu/GKI_KernelSU_SUSFS/actions), lalu pilih run sesuai target. Cek revisi yang dipakai. Kalau ada langkah yang gagal, buka log job-nya. Hasil yang sudah diunggah ada di bagian Artifacts pada ringkasan run.

Tabel ini berisi target build, bukan daftar HP yang didukung. Build yang berhasil di CI belum tentu sudah diuji di perangkat atau ROM-mu. Cek model perangkat, versi software yang terpasang, dan persyaratan kernel sebelum memakai artefak.

## Build targets

| Android | Linux kernel / Kernel Linux | Preset workflow |
| --- | --- | --- |
| 12 | 5.10 | [Android 12 workflow](.github/workflows/kernel-a12-5-10.yml) |
| 13 | 5.15 | [Android 13 workflow](.github/workflows/kernel-a13-5-15.yml) |
| 14 | 6.1 | [Android 14 workflow](.github/workflows/kernel-a14-6-1.yml) |
| 15 | 6.6 | [Android 15 workflow](.github/workflows/kernel-a15-6-6.yml) |
| 16 | 6.12 | [Android 16 workflow](.github/workflows/kernel-a16-6-12.yml) |

Upstream: [ReSukiSU-GKI](https://github.com/ReSukiSU-GKI/GKI_KernelSU_SUSFS). Packaging / Pengemasan: [AnyKernel3](https://github.com/osm0sis/AnyKernel3). License / Lisensi: [LICENSE](LICENSE).
