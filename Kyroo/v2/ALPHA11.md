# KYRO 13T · Alpha 11

**18 Desember 2026 · v2.0.0-alpha.11 · Kode 20012**

[Build dan verifikasi](BUILD-ALPHA11.md) · [WebUI](ui/app.ts) · [Pemantau](module/lib/monitor.sh)

## Perubahan yang terlihat

- **Suhu dan daya** dihapus dari Pengaturan. Informasi suhu, baterai, dan batas layar tetap ada di Monitor.
- **Hemat otomatis** dihapus bersama pintasan saat dicas dan daftar aplikasi pemicunya. Penghemat baterai bawaan Xiaomi tetap mengikuti pilihan pengguna.
- Di bagian atas WebUI, angka dan ikon **Suhu baterai** mengikuti data sensor baterai. Skala visual bergerak dari biru di 0 °C melalui hijau di 30 °C, jingga di 43 °C, lalu merah hingga 80 °C. Tema terang dan gelap menggunakan palet terpisah. Angka tetap menampilkan nilai yang dibaca meskipun di luar rentang warna. Jika data hilang, tampilan kembali netral dengan tanda “–”.

Warna membantu membaca perubahan suhu. Angka pada skala tidak menetapkan ambang aman. Tidak ada perubahan pada Thermal HAL, kebijakan pengisian, atau proteksi panas Android.

## Peralihan dari versi sebelumnya

[Konfigurasi](module/lib/config.sh) memvalidasi kolom lama untuk menjaga kompatibilitas. Pemantau tidak menggunakan lagi kondisi pengisian atau daftar aplikasi Hemat otomatis. Setiap penyimpanan mengosongkan kolom lama. Pemulihan profil dan riwayat sebelumnya juga tidak mengaktifkan kembali pemicu yang sudah dihapus.

Profil Hemat yang dipilih manual, Profil per aplikasi, Hemat saat layar mati, pengingat baterai dan Respons suhu KYRO tetap tersedia. Pemilihan profil tersebut terpisah dari Hemat otomatis.

Jika pembaruan langsung mewarisi batas lama saat perangkat panas, status Monitor menunjukkan **Pemulihan menunggu suhu turun**. Pemantau menunggu status yang dapat dipercaya sebelum memulihkan batas bawaan. Jika Android sudah mengganti suatu batas, KYRO menghormati perubahan tersebut.

## Verifikasi

- Pengujian Chromium mencakup 0–80 °C, nilai di luar rentang, sensor kosong, kedua tema dan kedua bahasa. Warna ikon dan angka sama. Pemeriksaan 801 titik pada masing-masing tema menghasilkan rasio kontras minimum lebih dari 5,4 banding 1 terhadap latar panel.
- Tes backend mencakup 23 kasus integrasi, sembilan kasus sesi dan boot, delapan kasus opsi, delapan kasus render, lima kasus cadangan, generator profil, pembacaan sensor dan dua rangkaian shell. TypeScript, ShellCheck dan KAM lulus.
- Di Xiaomi 13T, BusyBox menguji peralihan dari profil lama dengan data tiruan di direktori privat. Pengujian memastikan batas tidak dinaikkan saat status panas tinggi. Dalam simulasi setelah suhu turun, profil Bawaan tetap aktif meskipun ponsel berstatus mengisi daya.
- KernelSU mengenali Alpha 11 setelah pemasangan tanpa reboot. Seluruh 17 berkas runtime cocok dengan ZIP. Uji Chromium dengan jembatan ADB khusus baca menampilkan 40,0 °C berwarna jingga, sesuai pembacaan baterai saat itu. Tampilan ini belum diperiksa di WebView asli KernelSU.
- Penanda kesalahan inisialisasi yang sudah ada sebelum pembaruan tetap tersimpan. Perubahan tampilan ini tidak dimaksudkan untuk menghapus penanda tersebut.

## Kredit

Terima kasih kepada femmynuppu, @femii2, JUANIMAN, Ukriu, Nvdorman dan para pengembang KYRO, KernelSU, Android, MiCode, MediaTek dan Linux. [Audit PerfMTK](REA-PERFMTK-17.3.md) dan [riwayat arsitektur](ARSITEKTUR-KYRO.md) menjelaskan fitur terdahulu.
