# Android GKI Build

[English](#what-this-builds) · [Bahasa Indonesia](#apa-yang-dibangun)

## What this builds

One command builds a stock ARM64 Generic Kernel Image from Android's public
kernel sources. The output pairs the kernel with the exact Git revisions
used for that run. When two images differ, compare the manifests first.

| Android | Kernel | Architecture | AOSP manifest | Kleaf target |
| --- | --- | --- | --- | --- |
| 16 | 6.12 | ARM64 | [common-android16-6.12](https://android.googlesource.com/kernel/manifest/+/1e6983be370c1baf010f37ca80f93abb419ebc39/default.xml) | `//common:kernel_aarch64_dist` |

This is the only configured target. The initial tests use fixtures. A full
kernel build and device boot have not been verified. The result is a raw
kernel image, not a signed release, boot image or installer.

### Preview without downloading any source

From the project root with Python 3.10 or newer:

```sh
python3 -B gki.py plan
python3 -B -m unittest discover -s tests -v
```

The plan prints the Repo and Kleaf commands. The tests simulate external tools
and exercise the output checks, including failures. Neither command starts a build.

### Run a build

Use an isolated x86-64 Linux host with a current [Android Repo launcher](https://source.android.com/docs/setup/start/requirements#installing-repo),
Git configured for noninteractive use, Python 3.10+, GNU coreutils, typical
AOSP kernel build prerequisites, and network access to AOSP. The build crosses
from x86-64 to ARM64 using the toolchain in the manifest. Reserve a large
local volume. The script refuses to start below **80 GiB free** on the
output volume. This is a project guardrail, not an AOSP minimum or an
assurance that every build will fit. Plan extra space for host caches.

```sh
python3 -B gki.py build --output gki-output
(cd gki-output && sha256sum --check SHA256SUMS)
```

Choose a fresh output path under an existing directory. The script uses a
temporary source tree beside it and discards that tree on normal exit.
It never reuses an existing output bundle. Each run downloads a fresh checkout.

The [manual GitHub Actions workflow](.github/workflows/gki.yml) requires a
trusted, dedicated Linux x64 self-hosted runner with the custom label
`gki-build`, current runner software, and the same prerequisites. Use an
ephemeral runner without unrelated credentials. On the **Actions** tab, choose
**Stock Android 16 GKI**, then **Run workflow** on `main` and tick the
confirmation checkbox. Without a matching runner, the job queues instead
of starting. No runner is provisioned here. No pushes, schedules or pull
requests trigger a build. The job times out after five hours and requests
three days of artifact retention. Check your storage allowance before dispatch.

### Read the output

| File | What to check |
| --- | --- |
| `Image` | Uncompressed ARM64 Linux kernel. The script checks the header magic, not hardware compatibility. |
| `resolved.xml` | Per-project Git revisions exported with `repo manifest -r`. |
| `build.json` | Manifest commit, kernel/common commit, architecture and build label. |
| `SHA256SUMS` | Digests of the other three files. These detect changes, not the publisher's identity. |

The **manifest repository** is pinned. Some component revisions in that manifest
are moving branches. Consecutive builds can therefore differ; keep the resolved
manifest alongside each image. The runner exports only the four files above.

## Apa yang dibangun

Proyek ini menyiapkan kernel GKI standar untuk Android 16, Linux 6.12, ARM64.
Setiap hasil build disertai catatan revisi kode sumber. Kalau dua hasil build
berbeda, lihat dulu apa yang berubah di `resolved.xml`.

Baru ada satu target. Tes awal memakai data simulasi, jadi belum membuktikan
bahwa kompilasi penuh berhasil atau kernel bisa dipakai di perangkat tertentu.
Berkas `Image` bukan paket instalasi dan bukan `boot.img`.

### Cek sebelum build

Jalankan dua perintah ini dari folder proyek dengan Python 3.10 atau lebih baru.
Keduanya bisa dijalankan tanpa mengunduh source kernel.

```sh
python3 -B gki.py plan
python3 -B -m unittest discover -s tests -v
```

### Build di Linux atau lewat GitHub Actions

Gunakan mesin Linux x86-64 khusus dengan Repo versi terkini, Git yang sudah
dikonfigurasi, Python, GNU coreutils, dependensi build kernel AOSP dan akses
ke server AOSP. Skrip mensyaratkan ruang kosong minimal 80 GiB di volume
tujuan. Itu batas awal proyek ini, bukan jaminan ruangnya cukup. Sediakan
ruang tambahan untuk cache.

```sh
python3 -B gki.py build --output gki-output
(cd gki-output && sha256sum --check SHA256SUMS)
```

Pakai nama folder keluaran yang belum ada. Setiap kali dijalankan, skrip
mengunduh source baru, membangun kernel di folder sementara, lalu menyimpan
hasil yang lolos pemeriksaan. Folder sementara dibersihkan saat proses
berakhir normal.

Di GitHub, buka **Actions**, pilih **Stock Android 16 GKI**, lalu **Run workflow**
pada cabang `main` dan centang konfirmasinya. Build hanya berjalan di runner
Linux x64 milik sendiri berlabel `gki-build`. Tanpa runner yang sesuai,
pekerjaan akan mengantre. Gunakan runner sekali pakai yang tidak menyimpan
kredensial lain. Tidak ada build otomatis saat push atau pull request.
Batas waktu tiap build lima jam. Artefak disimpan selama tiga hari;
cek kuota penyimpanan sebelum memulai.

Simpan `Image`, `resolved.xml`, `build.json` dan `SHA256SUMS` bersama-sama.
Commit manifest utama dikunci, tetapi sebagian komponen masih mengikuti
cabang yang bisa berubah. Gunakan `build.json` untuk melihat commit kernel
dan `resolved.xml` untuk memeriksa revisi setiap komponen. Checksum hanya
memeriksa keutuhan berkas, bukan kecocokan kernel dengan ponsel.

## Sources and scope

This repository contains independent orchestration and tests. It does not
vendor kernel sources or copy a fork's history. AOSP sources and any resulting
artifacts remain subject to their respective licenses.

- [AOSP kernel build guide](https://source.android.com/docs/setup/build/building-kernels)
- [Android 16 kernel build definitions](https://android.googlesource.com/kernel/common/+/refs/heads/android16-6.12/BUILD.bazel)
- [ARM64 Linux image header](https://docs.kernel.org/arch/arm64/booting.html)
- [GitHub self-hosted runners](https://docs.github.com/en/actions/concepts/runners/self-hosted-runners)
