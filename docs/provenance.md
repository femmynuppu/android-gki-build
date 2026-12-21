# Source history and licenses

The [original stock builder](https://github.com/femmynuppu/android-gki-build/tree/d5d0d3186688552f6548f52701a427acdc69ed74) introduced [gki.py](../gki.py), its [offline tests](../tests/test_gki.py) and the [stock plan workflow](../.github/workflows/gki.yml). The [stock guide](STOCK-GKI.md) documents that path. It uses public [AOSP manifests](https://android.googlesource.com/kernel/manifest/) and records resolved revisions in `resolved.xml`.

The [source import](https://github.com/femmynuppu/GKI_KernelSU_SUSFS/tree/3c256cebf3a7d098c4fba1c47ddd65cedf03b624) brought in the customized kernel workflows, patches, tests, documentation and KYRO files. Git retains both histories. The additional branches keep their original revisions, so historical documents can still name the earlier repository.

## Build inputs

The [shared workflow](../.github/workflows/build.yml) fetches kernel sources at build time. The [Google catalog](../config/google-releases.json) records each kernel and manifest commit across Linux 5.10, 5.15, 6.1, 6.6 and 6.12. Catalog jobs use [branch-specific SUSFS pins](../config/catalog-sources.json) and the [shared component revisions](../config/upstream-lock-6.12.38.json). Older workflows can use the [legacy lock](../config/upstream-lock.json) and [legacy SUSFS list](../config/config). The manifest and specifications identify the revisions each job actually used.

The [imported workflow history](https://github.com/femmynuppu/android-gki-build/commits/3c256cebf3a7d098c4fba1c47ddd65cedf03b624/) includes work from ReSukiSU-GKI, [coolzyd9107](https://github.com/coolzyd9107) and [zzh20188](https://github.com/zzh20188).

The custom build uses [BakaSU](https://github.com/Baka-SU/BakaSU), [KernelSU](https://github.com/tiann/KernelSU), [SUSFS](https://gitlab.com/simonpunk/susfs4ksu), [NoMount](https://github.com/maxsteeel/nomount), [VPNHide](https://github.com/okhsunrog/vpnhide), [Baseband Guard](https://github.com/vc-teahouse/Baseband-guard) and [AnyKernel3](https://github.com/osm0sis/AnyKernel3). The 6.12.38 profile also uses [Google BBR](https://github.com/google/bbr) and [WildKernels patches](https://github.com/WildKernels/kernel_patches).

## License files

The import retains the [GNU GPL version 2 text](../LICENSE) at the repository root and the [GNU GPL version 3 text for the vendored NoMount files](../src/nomount/LICENSE). Refer to each component's notices and license, including those in downloaded AOSP projects. This note does not assign a new license to the original stock builder.

## Asal sumber

Repo ini menyatukan riwayat alat build AOSP standar dengan riwayat workflow kernel kustom. Gunakan [panduan stock](STOCK-GKI.md#apa-yang-dibangun) untuk build lokal dan [panduan workflow](MANUAL-BUILD.md) untuk paket AnyKernel3. Periksa revisi dan lisensi masing-masing komponen sebelum mendistribusikan hasil build.

## Project page

The [workflow design](WORKFLOWS.md) describes how BakaSU’s reusable jobs informed the project. OpenAI image generation produced the original phone and board illustrations. The chip animation uses an independent Blender model. GKI is software. The engraved chip and moving layers illustrate that software.

The phone layout draws on the [Xiaomi 13T Pro teardown](https://vrm24.com/instructions/how-to-disassemble-xiaomi-13t-pro/), [Xiaomi 13T port photographs](https://www.notebookcheck.net/Xiaomi-13T-Smartphone-in-review-The-budget-alternative-to-the-Xiaomi-13.780492.0.html) and [iFixit’s Galaxy S24 Ultra guide](https://www.ifixit.com/Guide/Samsung%2BGalaxy%2BS24%2BUltra%2BUSB-C%2BPort%2Band%2BDaughterboard%2BReplacement/175780). The illustrations show a typical layout and do not serve as repair diagrams.

The site serves [Space Grotesk](../web/fonts/space-grotesk-OFL.txt) and [IBM Plex Mono](../web/fonts/ibm-plex-mono-OFL.txt) locally under the SIL Open Font License.
