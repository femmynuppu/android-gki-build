<a href="https://femmynuppu.github.io/android-gki-build/">
  <picture>
    <source media="(prefers-reduced-motion: no-preference)" srcset="https://raw.githubusercontent.com/femmynuppu/android-gki-build/main/web/media/catalog-banner.webp">
    <img width="100%" alt="Android GKI Build. ARM64 kernels for Linux 5.10 through 6.12." src="https://raw.githubusercontent.com/femmynuppu/android-gki-build/main/web/media/catalog-banner.png">
  </picture>
</a>

# Android GKI Build

**[Configure a kernel](https://femmynuppu.github.io/android-gki-build/#targets)** · [Find an installer](https://femmynuppu.github.io/android-gki-build/#downloads) · [Run a workflow](https://github.com/femmynuppu/android-gki-build/actions/workflows/build-catalog.yml)

Build an ARM64 Generic Kernel Image from a Google Android kernel branch. Select a monthly release or LTS snapshot, choose the features and download the AnyKernel3 ZIP with its build report.

| Linux | Google Android kernel branches |
| --- | --- |
| [5.10](https://femmynuppu.github.io/android-gki-build/?series=5.10#targets) | `android12-5.10`, `android13-5.10` |
| [5.15](https://femmynuppu.github.io/android-gki-build/?series=5.15#targets) | `android13-5.15`, `android14-5.15` |
| [6.1](https://femmynuppu.github.io/android-gki-build/?series=6.1#targets) | `android14-6.1` |
| [6.6](https://femmynuppu.github.io/android-gki-build/?series=6.6#targets) | `android15-6.6` |
| [6.12](https://femmynuppu.github.io/android-gki-build/?series=6.12#targets) | `android16-6.12` |

## Choose the right source

Paste your phone’s `uname -r` into the [kernel selector](https://femmynuppu.github.io/android-gki-build/#targets). A Linux version can match more than one branch or month. For example, Google published 5.10.43 for several months. The selector links to the exact [kernel](https://android.googlesource.com/kernel/common/) and [manifest](https://android.googlesource.com/kernel/manifest/) commits.

Select **One release** or **Batch build**. The six switches control SUSFS, NoMount, VPNHide, ZRAM, TCP BBR and Baseband Guard. Each successful catalog job checks the requested features in the compiled configuration. Open its specifications to see the page size, actual release suffix, TCP default and ZRAM compressor.

## Start a build

In [Build Google GKI releases](https://github.com/femmynuppu/android-gki-build/actions/workflows/build-catalog.yml), choose **Run workflow** on `main`. Use `plan` to check your selection. Choose `build` to compile. If you lack write access, fork this repository and enable Actions in your fork.

From a clone, use Python 3.10 or later and an authenticated [GitHub CLI](https://cli.github.com/). These examples preview the entire catalog, then build one source and verify the downloads.

```sh
python3 scripts/build-catalog.py --family all --release all --plan --watch
python3 scripts/build-catalog.py --selection android15-6.6@2026-01 --download ./out
```

The [manual guide](docs/MANUAL-BUILD.md) covers feature selection, exact months, downloads and retries. The [workflow guide](docs/WORKFLOWS.md) explains the job graph. For an unmodified AOSP Image, use the [local stock builder](docs/STOCK-GKI.md).

## Read the results

| Artifact | What to check |
| --- | --- |
| AnyKernel3 | The installer contains the ARM64 Image at the ZIP root. Keep the ZIP intact. |
| Specifications | Read the English Markdown report, compare JSON files or inspect the final `kernel.config`. |
| BuildEvidence | Compare the source manifest, configuration, verification results and any QEMU logs. |
| GKI-results | Find each source, its job result and package links in Markdown or JSON. A failed job keeps its diagnostic entry. |

**Check the device before flashing.** A successful build cannot confirm that a vendor’s radio, camera or storage modules work on a particular ROM. Compare the Android branch, Linux series, KMI generation and page size. Keep a copy of the original boot image and a recovery method.

[Branch table and Indonesian guide](KERNEL-BUILD-OVERVIEW.md) · [Hardware and KMI limits](docs/MANUAL-BUILD.md#compatibility-limits) · [Report a build problem](https://github.com/femmynuppu/android-gki-build/issues/new?template=kernel-build.yml)

## Related work

[KYRO Alpha 11](Kyroo/v2/README.md) is a separate Xiaomi 13T KernelSU module. Its WebUI shows memory use, battery temperature and display refresh rate. The [module ZIP](Kyroo/v2/release/KYRO-13T-v2.0.0-alpha.11.zip) and [source ZIP](Kyroo/v2/release/KYRO-13T-v2.0.0-alpha.11-source.zip) remain separate from the kernel installer.

The project retains the stock builder and the history of [GKI_KernelSU_SUSFS](https://github.com/femmynuppu/GKI_KernelSU_SUSFS). See [source history and licenses](docs/provenance.md).
