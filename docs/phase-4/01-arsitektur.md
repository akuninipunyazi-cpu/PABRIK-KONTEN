# Arsitektur PHASE 4

```mermaid
flowchart LR
  A[Google Sheets: TikTok Publish] --> B[FastAPI: OAuth / approval]
  B --> C[(PostgreSQL: accounts + publications)]
  C --> D[Outbox / due scheduler]
  D --> E[Redis / Celery worker]
  E --> F[TikTok adapter]
  F --> G[TikTok Content Posting API]
  G --> H[Status webhook / fetch]
  H --> C
  C --> I[Google Sheets: publication status + URL]
```

## Komponen

| Komponen | Lokasi yang direncanakan | Tanggung jawab |
|---|---|---|
| OAuth dan publication API | `app/api/distribution.py` | Memulai OAuth, menerima callback, menerima persetujuan/jadwal, dan menyediakan status aman ke Apps Script. |
| Adapter TikTok | `app/distribution/tiktok.py` | Mengambil creator info, memvalidasi metadata/video, menginisialisasi Direct Post, mengunggah berkas, dan mengambil status. |
| Workflow/worker | `app/graphs/distribution.py`, `app/workers/distribution_tasks.py` | Memastikan eligibility dan approval, menjadwalkan serta menjalankan publikasi, menangani hasil asinkron. |
| Persistensi | `app/db/models.py`, migrasi Alembic | Menyimpan koneksi akun dan riwayat setiap publikasi, termasuk status dan idempotency. |
| Sheet | `integrations/google_sheets/Code.gs` | Menampilkan antrean publikasi, kolom metadata dan consent, serta hasil status/URL. |

## Perubahan data dan antarmuka

- Pertahankan tabel `publications`; tambahkan referensi `render_id`/versi, `scheduled_at`, waktu approval/consent, metadata kiriman yang disetujui, idempotency key, status platform, dan kode kegagalan yang aman.
- Tambahkan tabel akun platform untuk satu koneksi TikTok. Simpan open ID, nama tampilan, scope, expiry, dan access/refresh token terenkripsi. Client secret dan kunci enkripsi tetap di secret backend; jangan kirim ke model atau Sheet.
- Gunakan `VIDEO_APPROVED` sebagai syarat sumber. Publikasi mengacu pada render final persis yang disetujui, bukan sekadar `content_id`.
- Tambahkan OAuth connect/callback, endpoint persetujuan publikasi, endpoint pembacaan antrean/status, dan callback status TikTok yang tervalidasi. Apps Script hanya mengirim ID, pilihan yang disetujui, jadwal, dan consent; backend tetap pemilik state.
- Gunakan kontrak adapter internal untuk validasi, pengiriman, dan pemeriksaan status. Implementasikan TikTok saja pada Phase 4; platform lain menjadi pekerjaan fase berikutnya.

## Penjadwalan dan media

Celery saat ini tidak menjalankan Celery Beat. Gunakan tabel publikasi terjadwal dan dispatcher ringan yang mengklaim pekerjaan jatuh tempo secara atomik lalu mengirimnya melalui outbox/Redis. Worker harus aman jika event terkirim ulang.

Untuk video, gunakan transfer `FILE_UPLOAD`: backend streaming MP4 dari MinIO ke upload URL TikTok. Jangan memilih `PULL_FROM_URL` pada rilis awal karena TikTok meminta domain/prefix URL diverifikasi. [Panduan media transfer TikTok](https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide)

## Batas

- Tidak menambah analytics/performance polling; itu PHASE 5.
- Tidak menambah Instagram, YouTube, Facebook, dashboard baru, atau model agent publikasi.
- Tidak menaruh credential di Google Sheets atau memberikan token provider kepada LLM.
- Direct Post publik tidak boleh dianggap tersedia sebelum audit TikTok; mode unaudited hanya untuk uji `SELF_ONLY`.
