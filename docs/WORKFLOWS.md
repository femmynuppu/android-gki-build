# How Android GKI Build runs

Open [Build Android GKI](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml) and select a kernel. The default target is Android 16 with Linux 6.12.38. The workflow keeps its original filename so older command lines and bookmarks still work.

## From a selection to a ZIP

| Job | What it reads | What it produces |
| --- | --- | --- |
| [Validate targets](../scripts/gki_plan.py) | The [presets](../config/build-targets.json), source dates and the Android 16 lock | A build plan with the Android family, Linux sublevel, source month and revision. The `plan` mode ends here. |
| [Build ARM64](../.github/workflows/build.yml) | One release tuple per runner | An AnyKernel3 ZIP and an English report. The 5.x and 6.12.38 checks also produce BuildEvidence. |
| [Check the downloads](../.github/workflows/verify-packages.yml) | The original archives from this run | Per-target download links, archive digests, sizes and the Image digest, or a verification failure explaining what did not match. |

The `all` selection builds five kernels, with two jobs running at a time. A failed target leaves the others running. The final job checks each result. A missing report, wrong commit, inconsistent configuration or damaged ZIP fails the run. The check never runs code from the downloaded ZIPs.

The [verifier](../scripts/verify_packages.py) ties each package to the artifact ID in its report. When you rerun only the verification job, it checks the most recent report for each target. A failed report takes precedence over a successful older attempt. A full rerun creates new packages with an attempt number.

The [manual guide](MANUAL-BUILD.md) covers command lines, forks, custom inputs and the limits of the radio tests. The 6.12.38 profile has additional QEMU checks. Other profiles use their own build paths and do not inherit those test results.

## Why the jobs are separate

[BakaSU's manager workflow](https://github.com/Baka-SU/BakaSU/blob/fa2d5e6d9b12ad1afea5e3c36463aca3ef6b42cd/.github/workflows/build-manager.yml) separates target builds from packaging and names the artifacts passed between jobs. Its [module matrix](https://github.com/Baka-SU/BakaSU/blob/fa2d5e6d9b12ad1afea5e3c36463aca3ef6b42cd/.github/workflows/build-lkm.yml) builds modules for several kernel interfaces and architectures.

This project builds complete ARM64 images. Its selector pairs each Android family with a specific Linux release. Validation runs before the kernel download. A clean runner checks the published archives after packaging. The preset uses read-only repository access and never publishes a release or sends a message.

## Other entry points

- [Offline tests](../.github/workflows/checks.yml) check plans, ZIP validation and reports when build tooling changes. They need no device.
- [Family workflows](../KERNEL-BUILD-OVERVIEW.md#build-targets) cover additional source months. The [multi-family workflow](../.github/workflows/main.yml) handles optional releases.
- [Companion files](../.github/workflows/get-manager.yml) come from successful default-branch pushes in the upstream projects. One job selects the ARM64 phone APK from `Manager-release`. Another checks the SUSFS module ID. Each records the exact upstream run, source commit and digests. These files have separate version numbers from the kernel. The five-preset workflow keeps them separate.
- The [stock AOSP builder](STOCK-GKI.md) runs on a Linux host. It has a separate target manifest and verification path.
- [GitHub Pages](../.github/workflows/pages.yml) serves the [project page](https://femmynuppu.github.io/android-gki-build/). It lists recent manual builds from the public Actions API. Previews never replace a working download. Refresh checks GitHub again. Links disappear when GitHub expires the package.

## Local checks

Run these commands from the repository root. The last command serves the staged website on your machine.

```sh
python3 -B -m unittest discover -s tests
python3 -B build-helpers/test-manual-build.py
python3 -B scripts/gki_plan.py --target all
site=$(mktemp -d)
python3 -B scripts/build-site.py "$site"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$site"
```
