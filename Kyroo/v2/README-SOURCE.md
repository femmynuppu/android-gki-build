# KYRO 13T · Source Alpha 11

Modul KernelSU untuk Xiaomi 13T (`aristotle`), versi `v2.0.0-alpha.11` dengan kode versi `20012`. WebUI tersedia dalam bahasa Indonesia dan Inggris tanpa APK tambahan.

**Ekstrak arsip ini untuk membaca atau membangun kode.** Untuk membuat ZIP yang dapat dipasang melalui KernelSU, jalankan perintah berikut dari folder yang berisi README ini.

```sh
python3 package.py
```

Hasilnya ada di `release/KYRO-13T-v2.0.0-alpha.11.zip`. Perintah ini memakai JavaScript dan biner ARM64 yang sudah disertakan. Jika kamu mengubah TypeScript atau Rust, ikuti [panduan kompilasi dan pengujian](BUILD-ALPHA11.md) sebelum membuat ZIP modul.

## Mulai dari sini

- [Audit daemon 17.3](REA-PERFMTK-17.3.md) membahas hasil analisis statis enam subagen.

- [Catatan pengembang](ARSITEKTUR-KYRO.md) memetakan sepuluh bagian arsitektur KYRO, PerfMTK dan femii.
- [Laporan Alpha 11](ALPHA11.md) menjelaskan batas dukungan perangkat dan hasil uji 18 Desember 2026.
- [Panduan build](BUILD-ALPHA11.md) menjelaskan cara memeriksa checksum, mengompilasi kode, dan menjalankan tes tanpa mengubah ponsel.

## Peta kode

| Bagian | Berkas utama |
|---|---|
| Identitas dan pemasangan modul | [module.prop](module/module.prop), [customize.sh](module/customize.sh) |
| Jembatan WebUI, perintah dan pemantau | [kyroo.sh](module/kyroo.sh), [control.sh](module/lib/control.sh), [monitor.sh](module/lib/monitor.sh) |
| Konfigurasi, setelan perangkat dan mode game | [config.sh](module/lib/config.sh), [options.sh](module/lib/options.sh) |
| CPU, GPU, layar dan thread render | [perf.sh](module/lib/perf.sh), [generate.sh](module/lib/generate.sh), [render.sh](module/lib/render.sh) |
| ZRAM dan TCP BBR | [memory.sh](module/lib/memory.sh) |
| Pembacaan sensor dan status panel | [main.rs](metrics/src/main.rs), [sample.sh](module/lib/sample.sh), [format data](metrics/README.md) |
| Tampilan dan interaksi | [app.ts](ui/app.ts), [index.html](module/webroot/index.html), [style.css](module/webroot/style.css) |
| Pengujian | [Integrasi](tests/integration.py), [WebUI](tests/web.cjs), [profil](tests/generate8.py), [cadangan](tests/backup8.py), [opsi](tests/options8.py), [suhu](tests/thermal9.py), [sesi dan boot](tests/heat10.py), [render](tests/render8.py) |
| Pengemasan | [ZIP modul](package.py), [ZIP sumber](source_archive.py) |

## Batas penggunaan

Pilih **Respons suhu KYRO** untuk mengatur profil sesi ini dan setelah reboot. Aturan tersebut hanya mengubah profil KYRO. Sensor, HAL dan proteksi suhu bawaan Android tetap dikelola sistem. [Catatan rilis dan kredit](ALPHA11.md) menjelaskan hasil uji serta batas verifikasi.
