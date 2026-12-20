# Build an Android GKI kernel manually

The [preset workflow](../.github/workflows/manual-6.12.38.yml) defaults to **Android 16 · Linux 6.12.38 · KMI android16-5 · ARM64 · 4 KiB**. This target uses the [locked source revisions](../config/upstream-lock-6.12.38.json) and the `2025-09` Android manifest. The month identifies a kernel source branch. Check your phone separately for its security patch level.

## Run from GitHub

1. Open **Actions** in a repository where you have workflow dispatch access. If you lack access here, fork this project and enable Actions in your own fork.
2. Select [Build Android GKI](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml) and click **Run workflow**. Use the workflow in your fork if you made one.
3. Select `main`, keep `android16-6.12.38` or choose a [different preset](../config/build-targets.json). The `all` option schedules five builds, two at a time.
4. Select `plan` to check the target and source month without compiling. Select `build` for the kernel, then confirm.
5. Open **Summary** and wait for **Check the downloads**. A fresh runner downloads the original ZIPs and compares their SHA-256 digests, the ARM64 Image, the configuration and the reports. Each successful target gets its own download links. The preset workflow keeps files in Actions and sends no notifications.

The following commands preview every target locally, validate the five targets on GitHub, and start one Android 15 build. Run only the command you need.

```sh
python3 scripts/gki_plan.py --target all
python3 scripts/build-manual.py --target all --plan --watch
python3 scripts/build-manual.py --target android15-6.6.118 --download ./out
```

## What the Android 16 preset includes

The [shared workflow](../.github/workflows/build.yml) receives BakaSU, SUSFS, NoMount, VPNHide, Baseband Guard and enhanced ZRAM enabled. BBRv3 is the default TCP algorithm and LZ4KD is the default ZRAM codec. The preset leaves Droidspaces, NTSync, Re-Kernel, KPM, ZeroMount, extra SELinux hooks, OnePlus 8E support and Ghostlock off. The [6.12.38 verifier](../build-helpers/6.12.38/verify.py) checks the release, source revisions, actual kernel configuration and Image hash.

## Run from a terminal

Install Python 3.10 or later and a current [GitHub CLI](https://cli.github.com/). Authenticate with `gh auth login` if needed. The [script](../scripts/build-manual.py) starts a GitHub Actions runner, so you can use a laptop without the Android toolchain. For a stock build on Linux, follow the [stock guide](STOCK-GKI.md).

```sh
gh auth status
python3 scripts/build-manual.py --dry-run
python3 scripts/build-manual.py --download ./out
```

The helper reads the GitHub repository from the Git remote named `origin` and defaults to `main`. The dry run prints the command without contacting GitHub. The download option waits for the exact run and saves the original ZIPs to `out/run-<id>/`. It checks each GitHub SHA-256 digest and ZIP integrity. It refuses to overwrite different files.

| Goal | Command |
| --- | --- |
| Start a run and print its link | `python3 scripts/build-manual.py` |
| Watch without downloading | `python3 scripts/build-manual.py --watch` |
| Select a fork explicitly | `python3 scripts/build-manual.py --repo OWNER/REPO --ref main --watch` |
| Retrieve an existing run | `python3 scripts/build-manual.py --run-id 123456789 --download ./out` |
| Dispatch with GitHub CLI directly | `gh workflow run manual-6.12.38.yml --repo OWNER/REPO --ref main` |

Replace `OWNER/REPO` with the fork name and `123456789` with the numeric ID from the run URL. If your CLI accepts the dispatch without returning an ID, open the workflow page and use `--run-id`. Starting another build would create a duplicate. Interrupting a watcher does not cancel the remote job.

### Customize a target

Copy [the JSON example](../config/manual-6.12.38.json), edit it and run the [custom workflow](../.github/workflows/kernel-custom.yml) instead. This is a separate dispatch. Use matching versions and patch levels from the [preset workflows](../KERNEL-BUILD-OVERVIEW.md#build-targets).

```sh
cp config/manual-6.12.38.json my-build.json
python3 scripts/build-manual.py --inputs my-build.json --dry-run
python3 scripts/build-manual.py --inputs my-build.json --download ./out
```

Set `"cancel_susfs": false` in JSON to enable SUSFS. For 6.12.38, the workflow resolves an empty BakaSU ref or `main` to the pinned commit. Other BakaSU revisions require a corresponding source lock update. Kleaf supplies the release identity and source timestamp for this profile, even if you enter custom values.

## Read the results

Every kernel target using [build.yml](../.github/workflows/build.yml) runs the [English report generator](../build-helpers/build-report.py) at the end of the job. A matrix creates a separate report for each kernel. GitHub shows it on the run summary and attaches the following archives.

| Artifact | Contents and intended use |
| --- | --- |
| **AnyKernel3** | The original installer ZIP with an uncompressed ARM64 Image at its root. Keep the ZIP intact. |
| **Specifications** | `BUILD-SPECIFICATIONS.md`, `build-specifications.json` and the final `kernel.config` when available. These files are for inspection. |
| **BuildEvidence** | Verification outputs for 5.10, 5.15 and the locked 6.12.38 profile. The latter includes Module.symvers, the manifest, source locks and radio test logs. |
| **Rejects** | Diagnostic patch files, only when collected. |

The report separates requested settings, compiled states, source revisions, skipped checks and runtime evidence. Use the **ZIP SHA-256** to check a downloaded archive. **Image SHA-256** identifies the raw kernel inside it. Two builds may share a release string.

A failed job reports the steps that failed and the evidence available up to that point. A checkout failure, runner loss or hard cancellation may prevent a downloadable report. Open the job log in that case. A lock-only entry does not establish that a feature compiled. The full configuration is withheld when an embedded stock configuration would give misleading results.

## Compatibility limits

The [KMI compatibility profile](../build-helpers/6.12.38/boot/prepare-kmi.py) relaxes export restrictions. Its CRC exceptions are restricted to reference radio symbol and CRC pairs. The kernel still checks module layout. A module signature warning can appear with reference modules signed by a different key. Inspect **Limits and warnings** in the report before using a build.

The [radio test](../build-helpers/6.12.38/boot/radio/init.go) loads the [pinned Google modules](../build-helpers/6.12.38/boot/radio-modules.json) in an isolated ARM64 guest. It sends test frames in both directions between simulated Wi-Fi interfaces, registers and releases a virtual Bluetooth controller, and queries the NFC device list. An empty list is normal in QEMU. The [feature test](../build-helpers/6.12.38/boot/init.go) checks security module registration, TCP traffic and ZRAM.

Real Wi-Fi association, Bluetooth pairing, NFC tag reads and vendor-specific modules require testing on the intended device. Confirm the ROM, KMI, page size and boot layout. Keep the original boot image and a recovery method. The 4 KiB profile is unsuitable for a 16 KiB target.

## Maintainer workflows

Use [Check BakaSU and SUSFS companion files](https://github.com/femmynuppu/android-gki-build/actions/workflows/get-manager.yml) to download the optional ARM64 phone manager and SUSFS module without compiling another kernel. Each job checks the upstream ZIP hash and files. The run summary identifies the upstream source. The module ZIP is inside its download archive. The package check does not test compatibility with your installed kernel.

The [family selector](../.github/workflows/main.yml) defaults to Actions artifacts. Clear **Build every kernel family** before selecting individual families. Only an explicit release selection on this repository's `main` can publish a release. The release job verifies ZIP digests and uploads the archives to a draft before publication.

The [project page](https://femmynuppu.github.io/android-gki-build/) reads the [same target list](../config/build-targets.json) as the preset workflow. A [dedicated Pages job](../.github/workflows/pages.yml) deploys the site from `main`. The separate [source date refresh](../.github/workflows/update-pages.yml) runs manually.

The standalone [Telegram notice](../.github/workflows/send_bot_notice.yml) requires the owner's manual dispatch and repository-specific chat credentials. Release notifications stay off unless a maintainer enables `ENABLE_TELEGRAM_NOTICES` and configures the relevant secrets. The preset workflow uses neither integration.

## Check the helper without building

```sh
python3 -B build-helpers/test-manual-build.py
python3 -B build-helpers/6.12.38/test-verify.py
```
