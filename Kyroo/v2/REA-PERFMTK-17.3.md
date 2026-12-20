# Performa daemon PerfMTK 17.3

Enam subagen memeriksa satu sampel ARM64 dari [rilis PerfMTK 17.3](https://github.com/JUANIMAN/PerfMTK/releases/tag/v17.3) dengan metode REA. Audit ini menelusuri desain program. Tidak ada proses PerfMTK yang dijalankan, benchmark game, atau pengukuran pemakaian baterai.

**Kesimpulan utama.** Daemon memakai satu loop untuk menunggu peristiwa, timer untuk pekerjaan berkala, serta antrean terpisah untuk sebagian tugas yang lambat. Perpindahan profil, pembacaan FPS dan distribusi telemetri punya jalur masing-masing. Mekanisme tersebut tidak membuktikan FPS lebih tinggi atau waktu respons lebih singkat di Xiaomi 13T.

## Identitas dan metode

- Sampel `common/arm64-v8a/perfmtkd` berukuran 295.224 byte. SHA-256 `7f00c387e2863e9b7f522ad9a818d59e27d639e27b59812a7e25ba66de942d90` cocok dengan isi ZIP rilis. ELF64 AArch64 PIE, ditautkan dinamis, tanpa tabel simbol lengkap.
- [Bukti statis](REA-PERFMTK-17.3.json) mencatat identitas, dependensi, lokasi pemanggilan API dan penanda di data biner. Kolom `calls` memakai alamat instruksi di ELF. Kolom `markers` memakai offset berkas. Angka hanya berlaku untuk sampel ini.
- Analisis memakai `rea-binary-reversing`, LLVM objdump, pemeriksaan string dan rujukan instruksi ARM64, serta pencocokan dengan [modul](https://github.com/JUANIMAN/PerfMTK/tree/674d50777024e8029122261e62f43eaf3094484b) dan [sumber Manager](https://github.com/JUANIMAN/PerfMTK-Manager/tree/44d6f1fe183cee97acf7eba408444fff1b6fce96). Nama fungsi internal disimpulkan dari konteks jika simbol asli tidak tersedia.

## Alur eksekusi

```mermaid
flowchart TD
    Boot[Android selesai boot] --> Service[service.sh]
    Service --> Daemon[perfmtkd]
    Config[Perubahan konfigurasi] --> Events[epoll]
    App[Peristiwa proses dan aplikasi] --> Events
    Timer[Timer berkala] --> Events
    Daemon --> Events
    Events --> Profile[Pemilihan profil dan waktu tunda]
    Profile --> Work[Antrean pekerjaan driver]
    Work --> Cpu[CPU dan thread render]
    Work --> Gpu[GPU dan FPSGO]
    Work --> Vm[Manajemen memori]
    Events --> Tele[Telemetri]
    Tele --> Shared[Memori bersama]
    Shared --> Client[Manager]
    Tele --> Fallback[Aliran JSON atau CLI]
    Fallback --> Client
```

Diagram merangkum hubungan antarkomponen. Beberapa jalur eksekusi dapat berlangsung langsung tanpa antrean.

### 1. Proses utama dan pekerjaan latar

[Skrip layanan](https://github.com/JUANIMAN/PerfMTK/blob/674d50777024e8029122261e62f43eaf3094484b/service.sh#L71-L124) menunggu boot, memeriksa konfigurasi dan mengelola proses daemon. Di ELF, `timerfd_create` muncul pada `0x114c8`. Pemanggilan `epoll_wait` pada `0x1268c` menunggu hingga 32 peristiwa sekaligus. Timer dan inotify dapat membangunkannya. Ada tiga titik pemanggilan `pthread_create` serta dua titik `pthread_cond_wait`. Jumlah titik panggil tidak menentukan jumlah thread aktif saat perangkat diam.

**Dampak untuk KYRO.** [Pemantau KYRO](module/kyroo.sh) memeriksa kondisi sekitar enam detik sekali saat dibutuhkan. Penghematan dari perubahan ke model berbasis peristiwa baru bisa dinilai setelah membandingkan waktu bangun, CPU dan RAM pada perangkat yang sama.

### 2. Komunikasi dan telemetri

Daftar simbol serta kode menunjukkan jalur socket, pemetaan memori dan pengiriman deskriptor berkas. Sisi Android membuka socket dan mempertahankan koneksi selama data dipakai. [ShmLease.kt](https://github.com/JUANIMAN/PerfMTK-Manager/blob/44d6f1fe183cee97acf7eba408444fff1b6fce96/android/app/src/main/kotlin/com/perfmtk/manager/ipc/ShmLease.kt#L20-L59) memetakan halaman 4.096 byte untuk dibaca. [Decoder Dart](https://github.com/JUANIMAN/PerfMTK-Manager/blob/44d6f1fe183cee97acf7eba408444fff1b6fce96/lib/features/system/data/shm_telemetry_decoder.dart#L9-L27) menjelaskan struktur 2.784 byte di dalamnya.

[Manager](https://github.com/JUANIMAN/PerfMTK-Manager/blob/44d6f1fe183cee97acf7eba408444fff1b6fce96/lib/features/system/data/telemetry_stream_service.dart#L87-L171) membatasi interval pembacaan utama ke 250–1.000 ms. Ia menyalin sampel ke buffer lokal lalu membandingkan nomor urut sebelum mendekode data. Istilah *zero-copy* perlu dibatasi pada pengiriman melalui memori bersama. Masih ada penyalinan di sisi aplikasi. WebUI KYRO menerima JSON melalui KernelSU.

### 3. Profil CPU

Rujukan dekat `0x24e5c` menunjukkan pencarian kebijakan frekuensi CPU, pembacaan tabel dan governor. Jalur sekitar `0x39188` merujuk konfigurasi inti serta frekuensi maksimal. [Manager](https://github.com/JUANIMAN/PerfMTK-Manager/blob/44d6f1fe183cee97acf7eba408444fff1b6fce96/lib/features/perf_config/data/perf_config_repository.dart#L188-L227) juga memiliki jalur pembacaan sysfs jika deteksi awal gagal. Rumus kalibrasi semua SoC belum bisa dipastikan.

[Generator KYRO](module/lib/generate.sh) menggunakan tabel frekuensi yang benar-benar terbaca dan hanya menyediakan pemetaan kustom lengkap untuk tiga kelompok CPU beserta GPU yang dikenali.

### 4. GPU dan FPS

Ada rujukan pembacaan frekuensi GPU serta jalur GPU MediaTek sekitar `0x1534c`. Daemon juga menelusuri FPSGO/FSTB, memfilter sejumlah proses sistem, dan memiliki penanda `GAME_FPS` pada offset `0xae44`. Di [Manager](https://github.com/JUANIMAN/PerfMTK-Manager/blob/44d6f1fe183cee97acf7eba408444fff1b6fce96/lib/features/system/data/shm_telemetry_decoder.dart#L19-L26), FPS game mempunyai kolom tersendiri. Akurasi terhadap bingkai game yang benar-benar tampil belum diuji. KYRO melaporkan Hz panel secara terpisah.

### 5. Aplikasi aktif dan thread render

[Daftar profil](https://github.com/JUANIMAN/PerfMTK/blob/674d50777024e8029122261e62f43eaf3094484b/app_profiles.conf#L1-L7) memuat jeda 2.000 ms serta profil layar mati. Rujukan dekat `0x193d4` menunjukkan cabang yang membedakan aplikasi sasaran, launcher dan pergantian aplikasi biasa. Sebagian jalur dapat menerapkan profil segera. Rutinitas sekitar `0x31f50` memeriksa thread dan mengenali sejumlah nama thread game. Pemanggilan API afinitas menunjukkan kemampuan mengatur penempatan thread, tetapi tidak membuktikan hasil pada tiap mesin game.

### 6. Memori dan pemeriksaan ulang

Pada `0x2acb8` dan `0x2ad64`, daemon memeriksa node pengelolaan memori sebelum memproses nilai profil. [Pemasang](https://github.com/JUANIMAN/PerfMTK/blob/674d50777024e8029122261e62f43eaf3094484b/customize.sh#L408-L442) memigrasikan kombinasi preset tertentu pada perangkat dengan RAM hingga 8.192 MB. Ini tidak menjamin konfigurasi yang sama aktif pada semua perangkat.

Pemeriksaan ulang cabang pemulihan menunjukkan argumen 0 untuk `compaction_proactiveness` dan 100 untuk `vfs_cache_pressure`. Instruksi di `0x2b13c` dan `0x2b18c` mempersiapkan dua nilai itu untuk tujuan yang berbeda. Dugaan ketidaksesuaian log kompaksi tidak terbukti. Nilai akhir di kernel memerlukan pembacaan pada perangkat.

## Batas penerapan

KYRO Alpha 10 tidak menjalankan daemon atau pustaka PerfMTK. Ia hanya mengubah respons profil yang dikelola KYRO, menyimpan preferensi boot dan membedakan status suhu yang dipaksa. [Pedoman Android](https://source.android.com/docs/core/power/thermal-mitigation) menjelaskan peran Thermal HAL dan mitigasi panas. Pengujian ini tidak menunjukkan adanya manfaat performa dari menghapus konfigurasi vendor atau menonaktifkan sensor.
