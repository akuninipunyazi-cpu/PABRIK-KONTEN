# Workflow, Persetujuan, dan Status

## Alur publikasi

1. PHASE 3 menyimpan render final setelah QC dan review manusia mengubah statusnya menjadi `VIDEO_APPROVED`.
2. Apps Script mengisi tab `TikTok Publish` dengan akun tujuan, render preview, judul/caption, jadwal, dan status awal `NEEDS_PUBLISH_APPROVAL`.
3. Ketika reviewer membuka antrean, backend mengambil creator info terbaru dari TikTok. Sheet menampilkan nama akun, durasi maksimum, opsi privacy yang dikembalikan API, dan batas interaksi akun.
4. Reviewer melengkapi metadata dan membuat pilihan manual untuk privacy, komentar, duet, stitch, serta disclosure komersial. Tidak ada pilihan privacy atau interaksi yang aktif secara default. Untuk klien yang belum diaudit, reviewer juga mengonfirmasi bahwa akun bersifat privat. Sheet meminta approval publikasi dan consent eksplisit untuk mengirim video yang persis itu.
5. Backend memvalidasi status `VIDEO_APPROVED`, render/version, metadata, privacy yang tersedia, durasi, consent, waktu jadwal, serta status OAuth. Persetujuan dikunci pada render dan metadata tersebut.
6. Dispatcher menunggu `scheduled_at` (atau waktu sekarang jika reviewer memilih publikasi segera), lalu membuat satu pekerjaan idempotent. Perubahan video/caption/privacy setelah approval membatalkan approval dan meminta persetujuan baru.
7. TikTok adapter memulai Direct Post, mengirim MP4 secara chunked ke upload URL yang diberikan, lalu mencatat `publish_id` sebelum menunggu hasil platform.
8. Adapter menerima webhook status TikTok bila tersedia dan menjalankan fetch-status terjadwal sebagai fallback. Status akhir, publication ID, URL bila tersedia, waktu, dan kode error disinkronkan ke database dan Sheet.

TikTok mensyaratkan creator info terbaru, pemilihan privacy manual tanpa default, pilihan interaksi yang tidak tercentang secara default, dan consent sebelum pengiriman. [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines) Publikasi dijalankan oleh kode deterministik berizin `content:publish`, bukan oleh keputusan bebas LLM.

## Tab Google Sheets

Rencanakan tab `TikTok Publish` dengan kolom minimal:

| Kolom | Pemilik | Peran |
|---|---|---|
| Content ID, Render ID, Render Version, Preview URL | Sistem | Mengunci publikasi ke video yang disetujui. |
| TikTok Account, Video Title/Caption | Sistem/reviewer | Menunjukkan akun tujuan dan metadata yang akan dikirim. |
| Scheduled At | Reviewer | Waktu lokal yang dikonversi dan disimpan backend sebagai UTC. Kosong berarti publikasi segera setelah approval. |
| Privacy Level | Reviewer | Dropdown dari opsi terbaru TikTok; wajib dipilih dan tidak memiliki default. |
| Allow Comments / Duet / Stitch | Reviewer | Default tidak aktif; nonaktifkan opsi yang tidak diizinkan creator info. |
| Commercial Content Disclosure | Reviewer | Disclosure yang diwajibkan oleh aturan TikTok untuk konten komersial. |
| Publish Approval / TikTok Consent | Reviewer | Dua konfirmasi eksplisit terkait render dan metadata yang sama. |
| Status, TikTok Publication ID, Publication URL, Processing Note | Sistem | Progress/hasil yang aman ditampilkan. Jangan tulis token atau raw provider response. |

Apps Script tidak boleh memanggil TikTok langsung. OAuth, refresh token, validasi, dan posting hanya melalui backend.

## Status dan kegagalan

Status minimum: `NEEDS_PUBLISH_APPROVAL`, `SCHEDULED`, `PUBLISH_QUEUED`, `UPLOADING`, `PROCESSING`, `PUBLISHED`, `FAILED`, `CANCELLED`, `MANUAL_REVIEW`. Backend dapat memakai `PREPARING_MEDIA` dan `RENDERING_MEDIA` sebagai status internal saat membuat varian video TikTok.

- Token invalid/expired: coba refresh satu kali; jika gagal, hentikan jadwal dan minta reconnect.
- Rate limit atau gangguan sementara: retry terbatas dengan backoff, menghormati retry guidance dan kuota TikTok.
- Gagal validasi media, privacy, durasi, atau consent: jangan retry; minta koreksi reviewer.
- Timeout setelah inisialisasi/upload dengan hasil belum diketahui: periksa status memakai `publish_id` sebelum retry agar tidak membuat post ganda.
- TikTok status `FAILED`: simpan alasan aman dan arahkan ke `MANUAL_REVIEW` bila memerlukan intervensi akun.
- TikTok `PUBLISH_COMPLETE`: tandai `PUBLISHED`; simpan post ID/URL yang diberikan dan waktu final platform.
- Posting unaudited harus tetap `SELF_ONLY`; jangan tandai publik atau menyatakan sukses publik.
- Publikasi terjadwal atau yang menunggu worker dapat dibatalkan dari Sheet; setelah proses upload dimulai, status diarahkan ke pemeriksaan status platform.

Status Direct Post dapat diperiksa lewat webhook atau Fetch Status endpoint TikTok. [Get Post Status](https://developers.tiktok.com/docs/en/content-posting-api-reference-get-video-status)
