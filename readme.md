<div align="center">

# GKI KernelSU SUSFS
### Automated GKI Kernel Builder for BakaSU & SUSFS

**Automated Android GKI Kernel Builds | Integrated BakaSU + SUSFS + NoMount VFS**

[![Release](https://img.shields.io/github/v/release/femmynuppu/GKI_KernelSU_SUSFS?label=Release&style=flat-square&logo=github&logoColor=white&color=2ea44f)](https://github.com/femmynuppu/GKI_KernelSU_SUSFS/releases)
[![BakaSU](https://img.shields.io/badge/BakaSU-Supported-5AA300?style=flat-square)](https://bakasu.org/)
[![SUSFS](https://img.shields.io/badge/SUSFS-Integrated-E67E22?style=flat-square)](https://gitlab.com/simonpunk/susfs4ksu)
[![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue.svg?style=flat-square)](LICENSE)

---

</div>

## Build Android 16 GKI 6.12.38

[**Run the full 6.12.38 KMI Bypass workflow**](https://github.com/femmynuppu/GKI_KernelSU_SUSFS/actions/workflows/manual-6.12.38.yml) · [Manual build guide](docs/MANUAL-BUILD.md) · [Pinned sources](config/upstream-lock-6.12.38.json)

Choose **Run workflow** on `main` to build one ARM64, **4 KiB**, `android16-5` kernel. If you use a fork, open **Actions** in your fork or run this command from its clone with Python 3 and an authenticated GitHub CLI.

```sh
python3 scripts/build-manual.py --download ./out
```

The run summary lists the actual kernel release, components, module and boot tests, warnings and SHA-256 checksums in English. Download **AnyKernel3** for the installer. **Specifications** contains the report, and **BuildEvidence** contains detailed verification data when available.

> This development profile relaxes KMI export restrictions. Verify the target ROM, KMI and page size before installation. No phone is flashed by the workflow.

## Project overview / Gambaran proyek

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/gki-build-overview.png">
  <img width="100%" alt="Android GKI build: Android 12 to 16, GitHub Actions, and AnyKernel3 ZIP." src="assets/gki-build-overview.webp">
</picture>

Build targets, the workflow, and downloadable artifacts: [read in English](KERNEL-BUILD-OVERVIEW.md#english).

Target build, workflow, dan artefak yang bisa diunduh: [baca dalam bahasa Indonesia](KERNEL-BUILD-OVERVIEW.md#bahasa-indonesia).

## KYRO Alpha 11 for Xiaomi 13T

[KYRO](Kyroo/v2/) is an optional KernelSU module for the Xiaomi 13T (`aristotle`). Its WebUI shows live RAM and ZRAM usage, battery temperature and the actual display refresh rate. Install the [KYRO module ZIP](Kyroo/v2/release/KYRO-13T-v2.0.0-alpha.11.zip) separately through KernelSU Manager. The kernel builds do not bundle it.

Di [KYRO Alpha 11](Kyroo/v2/ALPHA11.md), warna angka dan ikon suhu baterai berubah mengikuti sensor. Informasi suhu dan daya tetap tersedia di Monitor. Gunakan penghemat baterai bawaan Xiaomi untuk menggantikan **Hemat otomatis**. [Panduan pemasangan dan kode sumber](Kyroo/v2/README.md).

## 📖 Overview

This repository provides an automated CI/CD build pipeline for **Android Generic Kernel Images (GKI)** featuring **BakaSU** (formerly ReSukiSU) and **SUSFS**. It supports all Android GKI versions from **Linux 5.10 up to 6.12**, packaged as **AnyKernel3** ZIP archives.

---

## Full 6.12.38 profile

The [manual workflow](.github/workflows/manual-6.12.38.yml) selects BakaSU, SUSFS, NoMount, VPNHide, Baseband Guard, BBRv3 and ZRAM with LZ4KD as the default. It runs two ARM64 QEMU tests, one for 27 reference modules and one for the kernel features. The guest uses simulated hardware. The [run report](build-helpers/build-report.py) separates requested settings, compiled options and test outcomes.

Other targets can have different defaults. Check their workflow and the report attached to the specific run.

---

## 📱 Compatibility Matrix

| Android Version | Linux Kernel | Supported Sublevels | Build Engine |
|:---:|:---:|:---:|:---:|
| **Android 12** | 5.10 | 66 – 246, LTS | Classic Clang + `build.sh` |
| **Android 13** | 5.15 | 41 – 178, LTS | Classic Clang + `build.sh` |
| **Android 14** | 6.1 | 25 – 176, LTS | Google Bazel / Kleaf |
| **Android 15** | 6.6 | 17 – 107, LTS | Google Bazel / Kleaf |
| **Android 16** | 6.12 | 23, 30, 38, 58, LTS | Google Bazel / Kleaf |

The [preset table](KERNEL-BUILD-OVERVIEW.md#build-targets) links to the exact target lists. A matching Linux series alone cannot establish device compatibility.

## Other build targets

Use [GKI Kernel Build - Custom](.github/workflows/kernel-custom.yml) to select another target. The [manual build guide](docs/MANUAL-BUILD.md) covers forks, CLI input files, downloads, checksums and interpreting a failed run. The Android family workflows run a matrix of builds.

---

## 🧪 Advanced Features

### 1. Droidspaces Container Support (Experimental)
Supports running chroot/containerized Linux distributions (systemd, OpenRC) on Android via [Droidspaces](https://github.com/ravindu644/Droidspaces-OSS) patches:
* `off` disables Droidspaces and is the setting in the full 6.12.38 workflow.
* `678`: Slot 6/7/8 patch (recommended for most devices)
* `123`: Slot 1/2/3 patch (alternative)
* `345`: Slot 3/4/5 patch (alternative)

### 2. Stock Config Camouflage (`/proc/config.gz`)
To match your device's exact factory kernel configuration:
1. Extract `/proc/config.gz` from your stock rom.
2. Decompress and rename it to `stock_defconfig`.
3. Place it in `config/stock_defconfig` in this repository.
4. The build pipeline will automatically detect it and use it as the config template.

---

## 🤝 Credits & Acknowledgments

* **[Baka-SU](https://github.com/Baka-SU/BakaSU)**: The next-generation KernelSU downstream root solution.
* **[simonpunk](https://gitlab.com/simonpunk/susfs4ksu)**: Author of SUSFS (Super User SUS FileSystem).
* **[osm0sis](https://github.com/osm0sis/AnyKernel3)**: AnyKernel3 template and core scripts.
* **[maxsteeel](https://github.com/maxsteeel/nomount)**: NoMount VFS implementation.
* **[vc-teahouse](https://github.com/vc-teahouse/Baseband-guard)**: Baseband Guard (BBG) protection.
* **[tiann](https://github.com/tiann/KernelSU)**: The original KernelSU creator.
* **[coolzyd9107](https://github.com/coolzyd9107)** & **[zzh20188](https://github.com/zzh20188)**: Original GKI builder workflow foundations.

---

<div align="center">

⭐ **If you find this project useful, please star the repository!**

</div>
