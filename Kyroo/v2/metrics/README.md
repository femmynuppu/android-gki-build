# Kyroo metrics helper

`kyroo-metrics` adalah program Rust baca-saja yang membaca procfs dan sysfs lalu mencetak satu baris JSON. Program tidak membuat daemon atau proses anak. WebUI mengatur interval polling.

## Format data

- `time` adalah waktu Unix dalam milidetik.
- `cpu` berisi satu tuple `[idle_ticks, total_ticks, frequency_khz]` untuk setiap nomor CPU. Inti offline atau tidak terbaca ditulis `[null, null, null]` agar indeks inti tidak bergeser. Beban CPU dihitung dari selisih dua sampel.
- `gpu` adalah beban dari GED MediaTek atau node beban devfreq yang terbaca. `gpuKHz` adalah frekuensi devfreq GPU dalam kHz.
- `touchHz` adalah laju laporan Goodix Xiaomi 13T jika node drivernya tersedia. Nilai ini hanya dibaca.
- `temp`, `cpuTemp`, `gpuTemp`, dan entri `temps` dinyatakan dalam Celsius. `temp` berasal dari sensor baterai. Suhu CPU dipilih dari label zona `cpu` atau `soc`, sedangkan suhu GPU dari label `gpu`.
- `ramTotal`, `ramAvail`, `swapTotal`, `swapUsed`, `zramTotal`, `zramUsed`, dan `zramPhys` dinyatakan dalam KiB. Kapasitas dan pemakaian ZRAM aktif berasal dari `/proc/swaps`. Pemakaian fisik berasal dari penghitung ketiga `mm_stat`.
- `zramAlgo` adalah algoritma terpilih jika dapat dibaca dengan jelas.
- `capacity`, `microamps`, `microvolts`, dan `cycles` memuat pembacaan baterai. `soh` menunjukkan kesehatan baterai dalam persen. `fullUAh` dan `designUAh` menunjukkan kapasitas penuh dan kapasitas desain dalam µAh. `charging` bernilai `true` untuk status Charging, `false` untuk status non-pengisian yang dikenali, atau `null` jika status tidak tersedia.
- `chargeType` membaca jenis sumber daya USB yang dikenal. `fastCharge` berasal dari status mode pengisian BMS. `inputSuspended` adalah status jeda masukan daya. `chargeControlEndThreshold` adalah ambang akhir pengisian dalam persen jika kernel menyediakan node tersebut. Nilai yang hilang atau tidak valid menjadi `null`.
- `psiSomeAvg10` dan `psiFullAvg10` adalah PSI memori untuk 10 detik terakhir, dalam persen. Keduanya dapat bernilai `null` jika `/proc/pressure/memory` tidak tersedia atau datanya tidak valid.
- `hz` membaca mode layar yang sedang aktif dari framebuffer atau DRM. Program tidak mengambil daftar mode yang didukung maupun setelan Android. `brightness` adalah tingkat backlight sebagai persentase dari `max_brightness`.

Argumen `brief` mengosongkan array `temps` dari keluaran JSON. Telemetri ringkas dipakai ketika halaman Monitor tidak sedang menampilkan rincian sensor suhu. Atribut sensor lainnya tetap disertakan. Tanpa argumen, program menghasilkan seluruh zona suhu.

Nilai yang tidak tersedia ditulis `null`, kecuali `temps` yang menjadi array kosong jika tidak ada zona yang dapat dibaca. Program tidak mengisi data yang hilang dengan perkiraan.

## Membangun pembaca sensor

Gunakan Rust dengan target `aarch64-unknown-linux-musl`. Jalankan kedua perintah berikut dari folder utama hasil ekstraksi. Skrip akan menyalin biner statis ARM64 ke dalam folder modul dan menampilkan tipe ELF serta checksum.

```sh
cargo test --manifest-path metrics/Cargo.toml --locked --offline
sh metrics/build.sh
```

Skrip membutuhkan `cargo`, `rustc` dan `rust-lld` dari toolchain aktif. Untuk membuat artefak di lokasi sementara, atur `KYROO_METRICS_OUT` sebelum menjalankan skrip.

Artefak Alpha 8 pada `module/bin/kyroo-metrics` berukuran **446.032 byte**. Nilai SHA-256 tercantum di bawah.

```text
6932fbb2502498557bf1df84107d6a53fad01de9ecead1122995426492fbe369
```

Checksum tersebut berlaku untuk executable yang tercantum. Hash ZIP KernelSU atau ZIP source berbeda. Memeriksa format ELF statis AArch64 tidak dengan sendirinya membuktikan kompatibilitas runtime pada setiap ROM atau kebijakan SELinux.
