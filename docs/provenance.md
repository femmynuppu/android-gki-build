# Project scope and provenance

Android GKI Build is a standalone project. It carries forward the idea of
documenting build targets in English and Indonesian, but its implementation
is independently written. The earlier fork remains a separate repository.
Its history, custom patches, packaging pipeline, private build notes and
release binaries are not part of this project.

The target matrix points directly to Android's public
[kernel manifests](https://android.googlesource.com/kernel/manifest/) and
follows the [AOSP kernel build guide](https://source.android.com/docs/setup/build/building-kernels).
Source is checked out at build time and is not vendored. The Git revisions
resolved for an individual build are recorded in `resolved.xml`. A pinned
manifest commit does not freeze the component refs it names.

AOSP checkout files and any resulting artifacts retain their respective
upstream licenses and notices. The earlier repository's license and
notices remain with its original material; no source files from that
repository were imported here. No license for this project's original
files is asserted by this provenance note.

## Asal sumber

Repo ini berdiri sendiri. Matriks build merujuk langsung ke manifest publik
AOSP. Workflow dan skrip ditulis ulang untuk build GKI standar. Kode,
patch, riwayat, dan rilis biner dari repo lama tidak dipindahkan. Lisensi
setiap komponen AOSP tetap berlaku.
