# Build an Android GKI kernel manually

[Choose a Google source](https://femmynuppu.github.io/android-gki-build/#targets) · [Open GitHub Actions](https://github.com/femmynuppu/android-gki-build/actions/workflows/build-catalog.yml) · [Find a package](https://femmynuppu.github.io/android-gki-build/#downloads)

The [catalog](../config/google-releases.json) covers Linux 5.10, 5.15, 6.1, 6.6 and 6.12. The Android prefix identifies the kernel branch. Check the [target table](../KERNEL-BUILD-OVERVIEW.md#build-targets) when a Linux series spans two Android branches.

## Run from GitHub

1. Open **Actions** and choose **Build Google GKI releases**. Use your own fork if you lack workflow access to this repository.
2. Click **Run workflow** on `main`. Choose a Linux series or `all`.
3. Choose a release selector from the table below. To build a specific branch, use the exact sources field.
4. Review the six feature switches. Choose `plan` to see the target list without compiling. Run again with `build` when the list is correct.
5. Open the run summary. Each target has a report, and the final job groups the results. The workflow publishes only Actions artifacts. It creates no release or tag.

| Release selector | Selection |
| --- | --- |
| `latest` | The newest published monthly source for each selected Android branch. This uses the checked-in catalog. |
| `lts` | One pinned LTS snapshot per branch, with the numeric sublevel from Google’s Makefile. |
| `all` | Every matching Google source month and LTS snapshot. Check the plan before starting this large job. |
| `2025-12` | Available source branches from that month. |
| `6.6.118` | The newest source month matching that version. For a repeated version, use an exact code to choose the month. |
| Exact sources | Comma-separated codes such as `android12-5.10@2025-09,android14-5.15@lts`. These override the family and release fields. |

The website accepts a full release string such as `5.15.194-android13-8`. It uses the Linux version and Android prefix to find candidates. It does not infer vendor compatibility. **Copy selection link** preserves the source, mode and features. **Save inputs JSON** downloads the fields for GitHub CLI.

## Run from a terminal

Install Python 3.10 or later and the [GitHub CLI](https://cli.github.com/). Sign in with `gh auth login`. Run the following from the repository root. If you work from a fork, clone that fork or pass `--repo OWNER/REPO`.

```sh
git clone https://github.com/femmynuppu/android-gki-build.git
cd android-gki-build
python3 scripts/google_releases.py validate
python3 scripts/batch_plan.py --family 5.15 --release all
```

The last two commands run locally. The next command starts a GitHub plan for all seven branches.

```sh
python3 scripts/build-catalog.py --family all --release latest --plan --watch
```

### Build one release

```sh
python3 scripts/build-catalog.py --selection android13-5.15@2025-12 --download ./out
```

### Choose features or retry selected jobs

```sh
python3 scripts/build-catalog.py --selection android14-6.1@2025-09,android15-6.6@2026-01 --features zram,bbr,bbg --watch
```

The helper enables all six switches when you omit `--features`. Pass a comma-separated subset or `none`. A disabled switch leaves the underlying source defaults in place. A driver may already exist in the original configuration.

| Switch | Evidence in a successful catalog build |
| --- | --- |
| `susfs` | The target’s SUSFS source revision and the compiled `CONFIG_KSU_SUSFS` setting |
| `nomount` | The NoMount revision and `CONFIG_NOMOUNT` |
| `vpnhide` | The VPNHide revision and `CONFIG_VPNHIDE` |
| `zram` | Compiled ZRAM support and codec options. Read `CONFIG_ZRAM_DEF_COMP` for the default. |
| `bbr` | Compiled BBR or BBRv3 support. Read `CONFIG_DEFAULT_TCP_CONG` for the selected default. Some sources retain CUBIC. |
| `bbg` | `CONFIG_BBG` and the Baseband Guard entry in the Linux security module list |

### Build a batch

```sh
python3 scripts/build-catalog.py --family 5.10 --release latest --watch
python3 scripts/build-catalog.py --family 6.12 --release lts --watch
python3 scripts/build-catalog.py --family all --release all --plan --watch
```

Replace the final `--plan --watch` with `--watch` to compile the whole catalog. If you downloaded the website’s JSON file, review its `mode` and dispatch the same settings directly.

```sh
gh workflow run build-catalog.yml --ref main --json < gki-inputs.json
```

### Download an earlier run

Replace `RUN_ID` with the number in the run URL. This never dispatches a second build.

```sh
python3 scripts/build-catalog.py --run-id RUN_ID --download ./out
```

The helper checks the GitHub SHA-256 and ZIP integrity before saving files under `out/run-RUN_ID/`. Downloading a whole batch can use several gigabytes. For a single package, expand its entry in [Downloads](https://femmynuppu.github.io/android-gki-build/#downloads). GitHub requires sign-in for Actions downloads. The catalog workflow keeps installers and evidence for seven days.

## Read the results

The report records source commits, compiler, observed release, requested settings, actual configuration, test results and warnings. An upload digest identifies the ZIP. An Image digest identifies the kernel inside. Both can change between builds with identical release strings.

A failed job can produce partial specifications and patch diagnostics. A missing result stays visible in the batch index. For transient failures, use **Re-run failed jobs**. For code changes, dispatch the failed source codes on the corrected branch.

## Compatibility limits

Compare the actual kernel release, Android branch, KMI generation, ROM and page size before installation. A monthly source label describes Google’s kernel branch. The ROM has its own security patch date. Google documents [GKI versioning](https://source.android.com/docs/core/architecture/kernel/gki-versioning) and [stable KMI](https://source.android.com/docs/core/architecture/kernel/stable-kmi).

One additional test profile applies to `android16-6.12@2025-09` (Linux 6.12.38, KMI android16-5, ARM64 4 KiB pages). This profile relaxes some KMI checks. Its [QEMU test](../build-helpers/6.12.38/boot/) loads reference modules, transfers traffic between simulated Wi-Fi interfaces, registers a virtual Bluetooth controller and queries the NFC device list. With all features selected, it also tests the compressors and TCP stack. Other source months do not inherit this evidence.

Actual Wi-Fi association, Bluetooth pairing, NFC reads and vendor modules need testing on the intended phone. Keep the original boot image and a recovery method.

## Other workflows

The [original preset form](https://github.com/femmynuppu/android-gki-build/actions/workflows/manual-6.12.38.yml) and [build-manual.py](../scripts/build-manual.py) remain available for earlier commands. The [advanced form](https://github.com/femmynuppu/android-gki-build/actions/workflows/kernel-custom.yml) accepts the [older JSON format](../config/manual-6.12.38.json). The catalog form expects the separate `gki-inputs.json` format.

[Companion files](https://github.com/femmynuppu/android-gki-build/actions/workflows/get-manager.yml) have their own upstream versions. A separate [stock builder](STOCK-GKI.md) compiles unmodified AOSP sources on Linux.
