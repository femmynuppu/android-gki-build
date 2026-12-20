[![Android GKI Build. ARM64 kernels for Android 12 to 16.](web/media/banner.png)](https://femmynuppu.github.io/android-gki-build/)

# Android GKI Build

**[Choose a kernel](https://femmynuppu.github.io/android-gki-build/#targets)** · [Download the latest package](https://femmynuppu.github.io/android-gki-build/#downloads) · [Open GitHub Actions](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml)

Build an ARM64 Generic Kernel Image with BakaSU and SUSFS. GitHub Actions packages the kernel as an AnyKernel3 ZIP. A separate runner downloads the files and compares their SHA-256 digests, kernel configuration and build reports.

## Run a build

Open [Build Android GKI](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml) and select **Run workflow** on `main`. Keep `android16-6.12.38` or choose another [preset](config/build-targets.json). Use `plan` to check the inputs, or `build` to compile and verify the ZIPs. If you lack write access, fork the project and enable Actions in your fork.

For other source months or feature combinations, use the [custom workflow](https://github.com/femmynuppu/android-gki-build/actions/workflows/kernel-custom.yml). For an unmodified AOSP Image, [build locally on Linux](docs/STOCK-GKI.md).

You can also start the same job from a terminal with Python 3.10 or later and an authenticated [GitHub CLI](https://cli.github.com/).

```sh
git clone https://github.com/femmynuppu/android-gki-build.git
cd android-gki-build
python3 scripts/build-manual.py --download ./out
```

The script follows the run it started and checks each ZIP against GitHub's SHA-256 digest. It saves the files under `out/run-<id>/`. If you use a fork, clone your fork instead or pass `--repo OWNER/REPO`. The [manual build guide](docs/MANUAL-BUILD.md) covers custom inputs and downloads from earlier runs.

### What the 6.12.38 profile changes

The [preset](.github/workflows/manual-6.12.38.yml) targets **ARM64, 4 KiB pages and KMI `android16-5`**. It includes BakaSU, SUSFS, NoMount, VPNHide and Baseband Guard. It uses BBRv3 for TCP congestion control and LZ4KD as the default ZRAM compressor. See the [source revisions](config/upstream-lock-6.12.38.json) for the exact inputs.

The KMI Bypass profile relaxes symbol export restrictions and allows a limited set of radio symbol version exceptions. Its [QEMU tests](build-helpers/6.12.38/boot/) load 27 reference modules, exchange Wi-Fi traffic between virtual interfaces, register a virtual Bluetooth controller and query the NFC device list. They cannot verify your phone's vendor drivers, Wi-Fi reception, Bluetooth pairing or NFC reader.

Check the ROM, kernel interface and page size before installing. A 16 KiB device needs a different build. Keep the original boot image and a recovery method.

## Read a completed run

Open the [run history](https://github.com/femmynuppu/android-gki-build/actions) and choose a build. The English summary shows the kernel release, compiler, source commits, compiled options, test results and warnings. Compare the Image SHA-256 values when two packages share the same release string.

| Artifact | What to do with it |
| --- | --- |
| **AnyKernel3** | Keep the ZIP intact for installation. |
| **Specifications** | Read the Markdown report or compare runs using JSON. The archive includes the final configuration when available. |
| **BuildEvidence** | Inspect the verification files. The 6.12.38 profile includes the manifest, module symbol table and QEMU logs. |

[How the jobs fit together](docs/WORKFLOWS.md) · [Android and kernel targets](KERNEL-BUILD-OVERVIEW.md) · [Panduan bahasa Indonesia](KERNEL-BUILD-OVERVIEW.md#bahasa-indonesia)

## Preview a stock AOSP build

From the repository root, print the source and build commands without downloading the kernel.

```sh
python3 -B gki.py plan --target android16-6.12
```

For a local build, [gki.py](gki.py) checks the Linux host and requires at least 80 GiB free on the output volume. It writes `Image`, `resolved.xml`, `build.json` and `SHA256SUMS` to a new directory. The [stock guide](docs/STOCK-GKI.md) covers all five targets and the offline tests.

## KYRO for Xiaomi 13T

[KYRO Alpha 11](Kyroo/v2/README.md) is a separate KernelSU module for the Xiaomi 13T (`aristotle`). Its WebUI shows memory use, battery temperature and display refresh rate. The [module ZIP](Kyroo/v2/release/KYRO-13T-v2.0.0-alpha.11.zip) and [source ZIP](Kyroo/v2/release/KYRO-13T-v2.0.0-alpha.11-source.zip) live in the repository. The kernel installer leaves KYRO out.

## Source history and licenses

This project combines the original stock builder with the kernel workflows from [GKI_KernelSU_SUSFS](https://github.com/femmynuppu/GKI_KernelSU_SUSFS). The [provenance notes](docs/provenance.md) identify the two histories, upstream components and license files.
