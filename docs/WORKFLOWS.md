# How Android GKI Build runs

[Build Google GKI releases](https://github.com/femmynuppu/android-gki-build/actions/workflows/build-catalog.yml) covers seven Android branches across Linux 5.10, 5.15, 6.1, 6.6 and 6.12. Users can [configure a release](https://femmynuppu.github.io/android-gki-build/#targets) or [select a batch](https://femmynuppu.github.io/android-gki-build/?batch=1&series=all&range=latest#targets).

## From Google source to a ZIP

| Stage | What happens |
| --- | --- |
| [Catalog](../scripts/google_releases.py) | Resolve Google’s common and manifest heads. Read the Linux version from the Makefile. If a branch has disappeared, check the superproject’s common commit. Exclude empty source placeholders. |
| [Plan](../scripts/batch_plan.py) | Match the series, release or exact codes and validate the feature names. The `plan` mode stops here. |
| [Sync](../scripts/sync_google.py) | Verify the recorded manifest, kernel commit and numeric Linux sublevel. Keep the resolved manifest for the build report. |
| [Build](../.github/workflows/build.yml) | Compile one ARM64 kernel per job with the branch’s build system. The catalog runs up to 12 of these jobs at a time, subject to GitHub’s runner capacity. |
| [Verify](../scripts/verify_features.py) | Read the compiled configuration, verify its SHA-256 and check the requested features. Stop before packaging when evidence disagrees. |
| [Report](../build-helpers/build-report.py) | Write English Markdown and JSON with source revisions, observed kernel release, compiler, checks, hashes and warnings. |
| [Collect](../scripts/batch_summary.py) | Compare the selected matrix against the reports. Write summary Markdown and JSON even when one target fails. |

A job name includes the Android branch, sublevel and source month. Archive names distinguish subsequent attempts. If one target fails, other kernels continue. In a partially successful run, use the individual job result and its matching artifacts.

The source preparation step checks for specific older APIs before applying the Linux stable [5.10 socket change](https://github.com/gregkh/linux/commit/aa400ccadf5961154bc62d15b474eed8818d60bd) or the [6.6 memory accounting fix](https://github.com/torvalds/linux/commit/6d065f507d82307d6161ac75c025111fb8b08a46). These upstream maintenance changes are part of the custom build. Google’s original commit identifies the starting source.

### Why the jobs are separate

[BakaSU’s manager workflow](https://github.com/Baka-SU/BakaSU/blob/fa2d5e6d9b12ad1afea5e3c36463aca3ef6b42cd/.github/workflows/build-manager.yml) separates target builds from packaging. Its [LKM matrix](https://github.com/Baka-SU/BakaSU/blob/fa2d5e6d9b12ad1afea5e3c36463aca3ef6b42cd/.github/workflows/build-lkm.yml) targets multiple kernel interfaces and architectures. This project builds complete ARM64 images, so the unit of work is one Google source release.

## Other entry points

- The [manual guide](MANUAL-BUILD.md) covers catalog commands, feature switches, the original preset form and the limits of QEMU tests.
- [Offline tests](../.github/workflows/checks.yml) check inputs, reports, artifact inspection and the stock tool without compiling a kernel.
- The [original five presets](../.github/workflows/manual-6.12.38.yml) use an independent [ZIP verifier](../scripts/verify_packages.py). They retain their separate command and filenames for older users.
- The [multi-family workflow](../.github/workflows/main.yml) retains its original family matrices and optional release step. Catalog builds never publish a release or send a notification.
- [Companion jobs](../.github/workflows/get-manager.yml) verify the upstream ARM64 phone APK and SUSFS module independently.
- The [stock AOSP builder](STOCK-GKI.md) has a separate target manifest and local Linux verification path.
- [GitHub Pages](../.github/workflows/pages.yml) serves the project from an allowlist. A public download index and live GitHub responses supply package metadata. Each entry includes its source month and expiration date.

## Update or validate the catalog

```sh
python3 scripts/google_releases.py refresh
python3 scripts/google_releases.py validate
git diff -- config/google-releases.json
python3 -B -m unittest discover -s tests
python3 -B build-helpers/test-manual-build.py
python3 -B scripts/batch_plan.py --family all --release all
```

Review the Google pins before committing the update. The [feature lock](../config/catalog-sources.json) records branch-specific SUSFS commits. [Shared component pins](../config/upstream-lock-6.12.38.json) identify the other components that the [catalog lock helper](../scripts/catalog_lock.py) selects. Check a specific build report for observed revisions.

## Preview the project page

```sh
site=$(mktemp -d)
python3 -B scripts/build-site.py "$site"
python3 -B scripts/package_index.py "$site/downloads.json"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$site"
```

The index command uses authenticated GitHub CLI access to public artifact metadata. You can omit it for local layout work.
