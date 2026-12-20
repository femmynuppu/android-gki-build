# KYRO Alpha 11 untuk Xiaomi 13T

KYRO adalah modul KernelSU untuk Xiaomi 13T (`aristotle`). Di WebUI, kamu bisa mengatur profil CPU dan GPU per aplikasi, memilih target refresh rate dan mode sentuh, lalu membandingkannya dengan pembacaan perangkat di **Monitor**. WebUI tersedia dalam bahasa Indonesia dan Inggris tanpa APK tambahan.

**KYRO is a standalone KernelSU module for the Xiaomi 13T.** Use the module ZIP in KernelSU Manager on ARM64 devices running Android 13 or later. The source ZIP contains the code, build scripts and tests. No separate app or kernel flash is required for devices already running KernelSU.

## Unduhan v2.0.0-alpha.11

| Berkas | Kegunaan | Verifikasi |
|---|---|---|
| [ZIP modul KernelSU](release/KYRO-13T-v2.0.0-alpha.11.zip) | Pilih berkas ini saat memasang KYRO. | [SHA-256 modul](release/KYRO-13T-v2.0.0-alpha.11.zip.sha256) |
| [ZIP kode sumber](release/KYRO-13T-v2.0.0-alpha.11-source.zip) | Ekstrak untuk membaca kode, menjalankan tes atau membuat ZIP modul. | [SHA-256 sumber](release/KYRO-13T-v2.0.0-alpha.11-source.zip.sha256) |

Untuk memasang, periksa [konflik dan langkah pemulihan](#peralihan-dan-pemulihan). Buka **Modul** di KernelSU Manager, pilih ZIP modul, lalu mulai ulang ponsel. Setelah itu, buka WebUI KYRO dan cek **Monitor**. Jika kamu memperbarui versi lama, ID modul tetap `kyroo_13t`.

## Yang berubah di Alpha 11

- Angka dan ikon **Suhu baterai** berubah dari biru ke merah mengikuti pembacaan sensor pada skala 0–80 °C. Saat sensor tidak terbaca, keduanya kembali ke warna netral dan angka diganti tanda “–”.
- **Suhu dan daya** dihapus dari Pengaturan. Suhu, daya baterai dan batas refresh rate tetap bisa dilihat di **Monitor**.
- KYRO tidak lagi mengaktifkan **Hemat otomatis** saat ponsel dicas atau aplikasi tertentu dibuka. Kamu bisa memakai penghemat baterai Xiaomi. Profil manual, profil per aplikasi dan penghematan saat layar mati tetap tersedia.

Warna suhu hanya membantu membaca perubahan sensor. Android tetap mengelola proteksi suhu. HyperOS juga bisa menurunkan refresh rate di bawah target yang dipilih. Lihat [hasil pengujian dan batas verifikasi](ALPHA11.md).

[Peta kode](README-SOURCE.md) · [Build dan pengujian](BUILD-ALPHA11.md) · [Arsitektur](ARSITEKTUR-KYRO.md) · [Analisis PerfMTK 17.3](REA-PERFMTK-17.3.md)

## Apa yang terjadi saat dibuka

WebUI memuat berkas lokal dari [webroot](module/webroot/). KernelSU menyediakan jembatan untuk memanggil [pengendali](module/kyroo.sh). Satu permintaan membaca dukungan perangkat dan konfigurasi. Setelah itu, WebUI mengambil satu sampel sekitar satu detik setelah sampel sebelumnya selesai. Pembacaan berhenti ketika halaman tersembunyi.

[Pembaca Rust](metrics/src/main.rs) mengambil penghitung CPU, frekuensi, suhu, RAM, swap, ZRAM, beban GPU, laju sentuh dan kecerahan. [Pembaca panel](module/lib/sample.sh) mengutamakan mode aktif SurfaceFlinger dan memakai DisplayManager sebagai cadangan, sekitar empat detik sekali. Angkanya menunjukkan Hz panel. Monitor tidak menghitung FPS game. Sistem menampilkan tanda “–” pada sensor yang gagal dibaca dan ketika belum ada dua sampel CPU.

Setiap sakelar langsung menyimpan pilihan. Di dialog profil dan layar, tekan **Terapkan** sekali. Peringatan ZRAM 12 dan 24 GiB meminta konfirmasi tambahan.

Tampilan mengikuti pengaturan terang atau gelap, menawarkan tombol tema dan menghormati preferensi pengurangan gerak. CSS meminta MiSans dari ponsel lalu memakai font sistem bila WebView tidak mengekspos MiSans. Tidak ada font, gambar atau pustaka yang diunduh saat berjalan. Ikon dan ilustrasi berupa SVG lokal.

## Kontrol dan batasnya

Untuk membuat profil per aplikasi, buka **Profil per aplikasi**, ketuk **Tambah aplikasi**, pilih paket, profil daya, laju layar, dan mode sentuh. Tekan **Terapkan**. Profil khusus mengikuti aplikasi yang sedang aktif. Penghematan saat layar mati dan Respons suhu KYRO didahulukan. **Muat profil sebelumnya** mengembalikan satu konfigurasi. **Profil tersimpan** menyediakan lima slot manual dan lima cadangan otomatis. Setiap salinan bisa dimuat atau dihapus. Keduanya mempertahankan ZRAM yang sedang dipakai.


| Pilihan | Cara kerja |
|---|---|
| Bawaan dan Performa | Keduanya mengembalikan batas yang diubah KYRO ke nilai awal. Performa tidak menaikkan voltase atau melakukan overclock. |
| Kustom | Ketuk **Batas CPU dan GPU** untuk memilih batas maksimum CPU 0–3, CPU 4–6, CPU 7 dan GPU Mali. Profil ini juga tersedia untuk aturan aplikasi setelah disimpan. |
| Hemat+ | Target 55% batas awal. Aplikasi dapat terasa lebih lambat. |
| Hemat dan Seimbang | Pilih frekuensi diskret tertinggi yang tidak melewati 70% atau 85% dari batas semula, selama masih di atas atau sama dengan batas minimum driver. Jika tidak ada kandidat, kontrol tersebut dilewati. Persentase ini titik awal desain dan belum dioptimalkan dengan benchmark. |
| Layar | Tawarkan Otomatis serta 60, 90, 120 dan 144 Hz jika terdeteksi. Opsi tetap meminta nilai minimum dan puncak yang sama. Pengendali menyimpan dan memeriksa preferensi MIUI beserta nilai minimum dan puncak. Monitor membedakan target dan laju aktual. HyperOS tetap berwenang mengubah mode panel. |
| Sentuhan | Pada Goodix 9916R v1.2.2, sakelar meminta mode 480 Hz. Saat dimatikan, KYRO memulihkan mode awal. Dalam pengujian, driver melaporkan 240 Hz, lalu 480 Hz dan kembali ke 240 Hz. |
| Respons suhu KYRO | Atur respons profil untuk sesi ini dan setelah reboot secara terpisah. [Monitor](module/lib/monitor.sh) membaca status suhu Android sebelum mengganti profil. |
| ZRAM | Penyiapan terpisah dengan pilihan 4, 6, 8, 12 dan 24 GiB. Opsi awal 8 GiB. Otomatis mengutamakan tepat `lz4k`, lalu algoritma saat ini bila tersedia. 12 dan 24 GiB memerlukan konfirmasi tambahan. |
| Inti kecil | Hanya perintah penyiapan `mkswap` dan `swapon` yang memakai afinitas setelah tes `taskset` berhasil. Kernel menentukan tempat kompresi berlangsung. |
| TCP BBR | Bottleneck Bandwidth and Round-Trip Time. KYRO memakai BBR jika kernel menyediakannya. Saat sakelar dimatikan, KYRO mengembalikan pilihan awal, termasuk jika sistem sudah memakai BBR. |
| RAM Guard | Mati sejak awal. Hanya melaporkan tekanan saat RAM tersedia ≤10% atau, bila data itu tidak terbaca, tekanan memori PSI. Pemantauan tambahan dapat menyebabkan lonjakan CPU. Fitur ini tidak disarankan. Tidak membuang cache dan tidak menghentikan aplikasi. |

[Pengelola profil](module/lib/perf.sh) menyimpan nilai awal sebelum menulis. [Pemantau kondisi](module/lib/monitor.sh) berjalan untuk target layar tetap, mode sentuh, respons suhu, profil per aplikasi, layar mati atau RAM Guard. Ia memeriksa pemicu tiap enam detik dan menyimpan status ketika berubah. Satu penguncian `flock` membatasi pemantau ke satu proses. Penguncian lain mencegah dua operasi tulis bersamaan.

[Pengelola memori](module/lib/memory.sh) memeriksa identitas perangkat blok, tabel swap dan mount. Ia tidak melepas swap aktif. Bila konfigurasi sudah cocok dan aktif, tidak perlu menyiapkan ulang. Jika swap sedang aktif dengan konfigurasi lain, perubahan ditolak. Kegagalan penyiapan memicu upaya pemulihan ukuran dan algoritma selama kondisi masih aman. Tidak ada angka kapasitas fiktif pada properti HyperOS. Hanya permintaan ZRAM eksplisit yang disimpan untuk diperiksa kembali saat boot.

## Batas akses

- Pemasang memeriksa kode perangkat `aristotle`, ARM64, Android 13 atau lebih baru dan BusyBox KernelSU. [Pengujian Alpha 11](ALPHA11.md) mencakup satu Xiaomi 13T Android 15 yang diperbarui langsung tanpa reboot. WebView bawaan KernelSU dan proses boot Alpha 11 belum diuji.
- Tidak ada aturan SELinux tambahan, perubahan status enforcing, penggantian PowerHAL, pemalsuan identitas, penyamaran root atau modifikasi pemeriksaan aplikasi bank. Kompatibilitas aplikasi bank belum diuji.
- [Konfigurasi](module/lib/config.sh) di `/data/adb/kyroo_13t` memakai direktori privat. Backend memvalidasi pilihan dan nama paket, membaca data sebagai teks, lalu mengganti konfigurasi dengan operasi pemindahan atomik. Tidak ada endpoint jaringan. Halaman tetap berada dalam konteks berhak tinggi yang disediakan KernelSU.
- [Pemeriksaan konflik](module/lib/control.sh) memblokir penerapan bila KYRO lama, femii, PerfMTK atau `thermal_engine_disabler_only` terdeteksi aktif, atau bila seluruh zona suhu yang terbaca nonaktif. Pemeriksaan ini terbatas pada daftar tersebut. KYRO tidak mengaktifkan kembali proteksi yang dimatikan modul lain.

## Peralihan dan pemulihan

1. Simpan cadangan dan catatan setelan saat ini. Periksa modul yang mengatur suhu, CPU, layar dan ZRAM di KernelSU Manager. Nonaktifkan modul yang bertumpang tindih, prioritaskan pemulihan proteksi suhu bawaan, lalu reboot. Penonaktifan modul lama bisa menyisakan properti atau setelan persisten.
2. Verifikasi bahwa status termal tidak dipaksa lagi, zona suhu kembali dikelola sistem, dan pembacaan sensor masuk akal. Jika masih ada anomali, hentikan pengujian dan pulihkan konfigurasi vendor yang diketahui baik.
3. Untuk uji terkontrol, pasang ZIP dari KernelSU Manager lalu reboot. Profil awal mengikuti sistem. BBR dapat diterapkan saat boot. Buka Monitor sebelum mencoba satu perubahan setiap kali. Setelan ZRAM memerlukan konfirmasi tersendiri.
4. Gunakan **Pulihkan setelan awal** selagi modul aktif dan tidak ada konflik. Profil, setelan layar, dan TCP dipulihkan dari nilai yang pernah disimpan. Jika swap sedang dipakai, pengelolaan ZRAM berikutnya dihentikan dan swap dibiarkan hingga reboot. Pemulihan v2 tidak membatalkan perubahan dari modul lain. Jika suatu tahap gagal, periksa lagi hasil aktual.

## Membangun dan menguji

Jalankan dari folder ini dengan TypeScript, Python 3, Rust beserta target `aarch64-unknown-linux-musl`, Playwright dan Chromium di mesin pengembangan. Hasil kompilasi JavaScript dan biner ARM64 sudah disertakan.

```sh
tsc -p ui
cargo test --manifest-path metrics/Cargo.toml --locked --offline
sh metrics/build.sh
sh tests/perf-engine.sh
sh tests/memory_test.sh
python3 tests/thermal9.py
python3 tests/heat10.py
python3 tests/integration.py
python3 tests/backup8.py
python3 tests/generate8.py
python3 tests/options8.py
python3 tests/render8.py
node tests/web.cjs
python3 package.py
python3 source_archive.py
```

Tes browser menerima variabel `CHROMIUM` untuk lokasi executable dan `SHOTS` untuk direktori tangkapan layar yang sudah ada. [Pembuat ZIP](package.py) memeriksa arsitektur dan format ELF, membatasi isi arsip, lalu membandingkan setiap entri dengan sumbernya.

## Kredit

Terima kasih kepada **femmynuppu**, **@femii2** untuk femii2_extended_13T, **JUANIMAN** untuk [PerfMTK](https://github.com/JUANIMAN/PerfMTK), **Kyroo** untuk HyperTweaks, **Ukriu** untuk HyperUnlock, **Nvdorman** untuk HyperCharge, serta pengembang [KernelSU](https://kernelsu.org/guide/module-webui.html), Linux, MediaTek dan [MiCode](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/bsp-aristotle-s-oss). Paket v2 memakai implementasi baru. Tidak ada biner PerfMTK, skrip femii, font Xiaomi atau log pribadi dalam ZIP.
