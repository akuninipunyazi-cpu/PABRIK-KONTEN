# Workflow, Metrik, dan Dashboard

## Pengumpulan terjadwal

1. Dispatcher mencari publikasi `PUBLISHED` yang memiliki `published_at` dan membuat satu pekerjaan untuk setiap tahap yang jatuh tempo berdasarkan waktu UTC.
2. Publikasi tanpa `platform_post_id`/identifier yang dibutuhkan adapter ditandai menunggu atau tidak tersedia; jangan mengirim ID internal database ke endpoint provider sebagai pengganti ID video.
3. Worker mengunci pekerjaan, memeriksa apakah tahap telah berhasil, memanggil adapter dan memvalidasi respons. Snapshot sukses/parsial disimpan secara transaksional; retry untuk tahap yang sama memperbarui status pekerjaan, bukan membuat snapshot duplikat.
4. Gangguan sementara dan rate limit masuk retry terbatas dengan exponential backoff dan jitter. Kegagalan permanen seperti scope ditolak memerlukan reconnect/perbaikan konfigurasi; jangan retry tanpa batas. Jika provider belum menyediakan angka, simpan sebagai `NULL` dan status `PARTIAL`/`UNAVAILABLE`.
5. Setelah snapshot tersimpan, backend menyajikan proyeksi ringkasan dan detail. Apps Script hanya membaca/menampilkan data dari backend, tidak memegang token media sosial.

Jadwal default yang disepakati adalah 1 jam, 24 jam, 3 hari, dan 7 hari setelah publikasi. Waktu pengambilan aktual dapat bergeser karena antrean, kuota, atau ketersediaan API; simpan `captured_at` aktual agar laporan tidak mengklaim waktu target sebagai waktu observasi.

## Normalisasi dan analisis

Nama kanonis yang disediakan: views, likes, comments, shares, saves, watch time, average watch time, dan retention. Semua metrik opsional kecuali yang benar-benar dilaporkan provider. Pertahankan platform, provider field, unit, dan definisi di setiap snapshot. Perbandingan lintas platform harus menampilkan metrik bernama sama sebagai perbandingan indikatif saja bila definisi provider berbeda.

Hitung engagement rate internal roadmap sebagai:

`(likes + comments + shares) / views * 100`

Jika views nol/null atau salah satu komponen tidak tersedia, hasilnya null dan dashboard menjelaskan metrik tidak cukup; jangan bagi dengan nol atau menganggap field kosong sebagai nol. Labelkan **Engagement Rate (internal)**. Ini bukan engagement rate resmi platform. Gunakan SQL/Python untuk agregasi deskriptif: total publikasi, views/engagement, tren snapshot, konten dengan views dan engagement tertinggi, serta ringkasan kategori, format, waktu publikasi, platform, dan durasi versus watch time bila datanya cukup.

## Google Sheets

Tambahkan tab sistem `Analytics Dashboard` dan `Analytics Detail` melalui integrasi Apps Script yang ada.

| Tab | Isi |
|---|---|
| Analytics Dashboard | Total publikasi, total views yang tersedia, engagement internal, ringkasan per platform, top content, dan tren snapshot menurut tahap. |
| Analytics Detail | Content ID, publication ID internal, platform, URL, `published_at`, tahap/waktu snapshot, metrik tersedia, provenance/definisi singkat, dan status pengumpulan. |

Backend menjadi sumber kebenaran; Sheet hanya proyeksi yang dapat disegarkan dan tidak boleh mengubah snapshot. Tampilkan `—`/`N/A` untuk null, bukan 0. Batasi konten/API response yang disalin ke Sheet pada data agregat dan metrik yang diperlukan; jangan tampilkan credential atau raw response provider.

## Status yang terlihat operator

Status minimal untuk pekerjaan: `PENDING`, `RUNNING`, `RETRY_WAIT`, `SUCCEEDED`, `PARTIAL`, `WAITING_FOR_PUBLICATION_ID`, `NOT_CONFIGURED`, `UNAVAILABLE`, `FAILED`. Sertakan waktu update dan kode pesan aman yang bisa ditindaklanjuti, misalnya reconnect akun, tunggu kuota pulih, atau provider tidak menyediakan metrik tersebut. Status pengumpulan analytics tidak mengubah status publikasi Phase 4.

Untuk KPI yang menghitung views/engagement, gunakan snapshot sukses/parsial terbaru per publikasi atau filter satu snapshot stage; jangan menjumlahkan 1h + 24h + 3d + 7d karena metrik tersebut umumnya kumulatif dan akan menghitung publikasi berulang. Jumlah publikasi dihitung dari publication record unik. Grafik perkembangan membandingkan titik snapshot dari cohort yang jelas.
