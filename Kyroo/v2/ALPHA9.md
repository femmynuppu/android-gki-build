# KYRO Alpha 9 · Xiaomi 13T

**17 Desember 2026 · Versi 2.0.0-alpha.9 · Kode 20010**

[Audit arsitektur](ARSITEKTUR-KYRO.md) · [Panduan build](BUILD-ALPHA9.md) · [Kode WebUI](ui/app.ts)

Paket ini siap untuk pengujian lokal. Ponsel masih menjalankan Alpha 8 saat pemeriksaan. Tidak ada perubahan setelan, pemasangan modul baru atau reboot.

## Perubahan WebUI

Higgsfield menghasilkan satu konsep antarmuka melalui GPT Image 2.6. Desainnya diterapkan ulang dalam HTML, CSS, TypeScript dan SVG lokal. KYRO tidak memuat gambar konsep, pustaka jarak jauh atau font dari internet. Judul, tombol, notifikasi dan nama modul menggunakan **KYRO**. KernelSU tetap mengenali ID lama `kyroo_13t`.

- Dua meter menampilkan pemakaian RAM terhadap kapasitas total serta ZRAM terhadap swap aktif. Suhu baterai, refresh rate panel dan mode sentuh tetap terlihat di atas tab.
- **Suhu dan daya** membuka diagnostik. Periksa status Android, kesiapan Thermal HAL, suhu dan status permukaan SKIN, zona aktif, batas HyperOS dan termal, serta laju layar yang dilaporkan DisplayManager dan SurfaceFlinger. Angka “–” menandakan data tidak tersedia.
- Saat aturan pengisian mengaktifkan profil Hemat, KYRO menampilkan pemicunya. Pintasan **Matikan Hemat saat dicas** hanya mengubah aturan tersebut. Jika status Android atau SKIN mencapai tingkat 3 ke atas atau data belum lengkap, kartu menampilkan **Lihat diagnostik**. Menu **Hemat otomatis** tetap tersedia. Profil aplikasi lain dapat mengambil alih saat pemicu pengisian dilepas.
- **Respons suhu KYRO** adalah aturan tambahan yang bisa dimatikan. Jika diaktifkan, status gagal dibaca akan ditandai dengan pemicu `thermalUnknown`. Setelah pembacaan kembali valid, pemantau mengevaluasi ulang profil. Aplikasi tidak mematikan sensor, Thermal HAL, Power HAL, atau proteksi pengisian.

## Temuan pada 13T

Selama pemeriksaan melalui ADB, target utama 120 Hz, profil utama Bawaan, aturan Hemat saat dicas aktif, sedangkan respons suhu tambahan KYRO nonaktif. Pemantau mencatat `charging` dan profil efektif `battery:120`. Profil Hemat dapat membatasi frekuensi CPU dan GPU. Tidak ada perintah dari KYRO untuk membatasi arus pengisi daya.

| Pembacaan | Hasil | Interpretasi |
|---|---|---|
| Batas layar | HyperOS 120 Hz, batas termal 60 Hz pada sebagian sampel, SurfaceFlinger 60 Hz | Batas termal memang muncul, tetapi panel juga sempat 60 Hz ketika batas itu tidak terbaca. Belum ada bukti bahwa itu satu-satunya penyebab. |
| Suhu | 53 dari 54 zona yang melaporkan mode aktif. SKIN sempat berstatus 0 saat Android berstatus 3. Pada sampel terakhir SKIN 53,0 °C dan keduanya berstatus 3. | Status Android dan satu sensor dapat berbeda. Sensor SKIN tidak menunjukkan suhu baterai. |
| Pengisian | USB PD, mode pengisian cepat BMS tidak aktif. Dua contoh daya bersih baterai sekitar 1,93 W dan 5,82 W. | Angka dihitung dari arus dan tegangan baterai pada dua waktu berbeda. Daya adaptor dan penyebab pengisian lambat belum diukur. |
| Game | Tidak ada sesi game atau pengukuran waktu bingkai. | Hz panel tidak dapat digunakan sebagai hasil pengukuran FPS. |

Android menjelaskan peran [Thermal HAL dan layanan termal](https://source.android.com/docs/core/power/thermal-mitigation) serta [tingkat keparahan](https://developer.android.com/reference/android/os/PowerManager#THERMAL_STATUS_SEVERE). Xiaomi membahas [pembatasan performa saat ponsel panas](https://www.mi.com/global/support/faq/details/KA-571243/) dan [panas saat pengisian](https://www.mi.com/global/support/faq/details/KA-515635/).

Salinan femii memuat skrip untuk ZRAM, VM, TCP dan ekspansi memori HyperOS. `action.sh` membaca suhu baterai. Pemeriksaan tidak menemukan fitur untuk mematikan semua sensor. Pada PerfMTK 17.3, konfigurasi termal terlihat di Manager. Detail kerja daemon native tidak dapat dipastikan dari kode yang tersedia.

## Verifikasi

Tes memeriksa 21 kasus integrasi, 8 kasus opsi, 8 kasus render, 5 kasus cadangan, generator, penguraian data termal dan dua rangkaian shell. WebUI diuji dengan Chromium dan simulasi jembatan KernelSU, termasuk pergantian bahasa, mode gelap, ukuran layar, data hilang, antrean sakelar dan pintasan Hemat. ShellCheck dan KAM memeriksa skrip modul.

Pembaca Alpha 9 dijalankan melalui shell ADB dalam mode baca. Chromium menerima data dari 8 inti dan 49 pembacaan suhu. Uji ini memakai biner Rust Alpha 8 yang sama dengan yang dikemas untuk Alpha 9. WebView asli KernelSU, pemasangan, jalur boot dan pengaruh ke FPS atau kecepatan pengisian belum diuji untuk versi baru.

## Kredit

Terima kasih kepada femmynuppu, @femii2, JUANIMAN dan kontributor PerfMTK, pembuat HyperTweaks, Ukriu, Nvdorman, serta pengembang KernelSU, Android, Linux, MediaTek dan MiCode. [PerfMTK 17.3](https://github.com/JUANIMAN/PerfMTK/releases/tag/v17.3) dan [PerfMTK Manager](https://github.com/JUANIMAN/PerfMTK-Manager) menjadi referensi arsitektur. Tidak ada biner pihak ketiga dari kedua proyek dalam ZIP KYRO.
