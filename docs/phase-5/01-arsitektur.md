# Arsitektur dan Data PHASE 5

## Alur komponen

```mermaid
flowchart LR
  A[(Publications: PostgreSQL)] --> B[Analytics Scheduler]
  B --> C[Outbox / Redis]
  C --> D[Celery Analytics Worker]
  D --> E[LangGraph Analytics Subgraph]
  E --> F{Harness: analytics_agent tools}
  F --> G{Platform Adapter}
  G --> H[ TikTok API ]
  G --> I[ Instagram Graph API ]
  G --> J[ YouTube Analytics API ]
  G --> K[ Facebook Graph API ]
  H --> L[Normalize + derive]
  I --> L
  J --> L
  K --> L
  L --> M[(Analytics snapshots)]
  M --> N[Backend read projection]
  N --> O[Google Sheets dashboard]
```

Scheduler mengikuti pola dispatcher/outbox dan worker yang sudah dipakai aplikasi; jangan menganggap Celery Beat tersedia. Komponen analytics membaca publikasi yang sudah `PUBLISHED`, menentukan jadwal yang jatuh tempo, dan menerbitkan pekerjaan idempotent. Worker memulai Analytics Subgraph LangGraph sesuai pola TAD: load publications → check schedule → fetch metrics → normalize → calculate derived metrics → save snapshot → lanjut ke publikasi berikutnya. Subgraph memakai tool registry/Harness dengan role `analytics_agent`; tools hanya boleh membaca publikasi dan analytics, mengambil metrik provider, serta menyimpan snapshot. Tidak ada izin publish, mengubah approval, atau mengubah konten.

## Kontrak data

Tambahkan model dan migrasi `analytics_snapshots` dengan relasi FK ke `publications.id` (UUID internal). Satu baris mewakili satu publikasi pada satu tahap snapshot; gunakan unique constraint `(publication_id, snapshot_stage)` agar retry tidak menggandakan hasil. Tahap terkontrol: `1H`, `24H`, `3D`, `7D`. Simpan `captured_at`, metrik kanonis nullable, dan JSON metadata provider berisi nama/versi sumber serta definisi atau unit metrik platform.

Metrik kanonis: `views`, `likes`, `comments`, `shares`, `saves`, `watch_time_ms`, `average_watch_time_ms`, dan data retensi bila tersedia. Pertahankan nilai asli dan unit/provider field dalam metadata agar normalisasi dapat diaudit. Nilai `NULL` berarti tidak tersedia/tidak didukung; nilai `0` berarti provider secara eksplisit melaporkan nol. Metrik audience retention yang berbentuk deret segmen disimpan sebagai JSON dengan posisi/waktu segmen dan nilainya, bukan dipaksakan menjadi satu angka.

Sediakan catatan/status pekerjaan pengumpulan terpisah atau metadata job yang memuat `PENDING`, `RUNNING`, `RETRY_WAIT`, `SUCCEEDED`, `PARTIAL`, `UNAVAILABLE`, dan `FAILED`, beserta `attempt_count`, `next_attempt_at`, `last_error_code` aman. Ini menjaga kegagalan provider tetap terlihat tanpa menulis snapshot kosong seolah-olah sukses. Data provider mentah sensitif tidak disimpan penuh; simpan hanya field yang diperlukan untuk metrik dan audit.

## Adapter dan akses platform

- **TikTok:** adapter memakai ID video milik akun terotorisasi dan scope baca yang diperlukan, selain scope publikasi yang sudah ada. TikTok Display API mendokumentasikan `video.list` dan field metrik video seperti `view_count`, `like_count`, `comment_count`, dan `share_count`; minta persetujuan scope tambahan saat OAuth. [Dokumentasi video query](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-query)
- **Instagram:** gunakan Instagram Insights untuk media/Reels akun Professional yang berhak mengaksesnya. Metrik bergantung jenis media, izin, dan versi Graph API; implementasikan hanya field yang didukung oleh respons dan akun. [Referensi Insights Meta](https://developers.facebook.com/docs/insights/references/)
- **YouTube Shorts:** gunakan YouTube Analytics API untuk metrik kanal/video yang diotorisasi, seperti views, likes, comments, shares, dan watch time saat tersedia. Identifikasi publikasi dengan video ID. [Daftar metrik YouTube Analytics](https://developers.google.com/youtube/analytics/metrics)
- **Facebook Reels:** gunakan insights untuk video/Reel/Page yang terhubung dan berizin. Simpan definisi spesifik seperti play/view dan retention sesuai nama metrik provider; jangan samakan otomatis dengan views platform lain. [Referensi video insights Meta](https://developers.facebook.com/docs/graph-api/reference/video/video_insights)

Setiap adapter menerapkan kontrak internal yang sama: validasi identifier dan akun, fetch metrik sesuai snapshot, kembalikan nilai terstandardisasi plus provenance, dan petakan error provider ke kode aman/retryability. Provider yang belum dikonfigurasi menghasilkan status eksplisit `NOT_CONFIGURED`/`UNAVAILABLE`, bukan data sintetis. Pengambilan, normalisasi, agregasi, dan persistensi tetap deterministik; LLM tidak dibutuhkan untuk menafsirkan angka atau memilih tindakan eksternal.
