# Audit Kesiapan Menjalankan Kode — 11 Desember 2026

**Ruang lingkup:** seluruh kode runtime (`app/`, `migrations/`, `integrations/google_sheets/`, `video-renderer/`), konfigurasi, dan test di `tests/`.
**Sifat audit:** eksekusi lokal (statis + runtime terbatas). Tidak ada panggilan live ke OpenAI, ElevenLabs, TikTok, Meta, YouTube, atau Google Sheets.

## Lingkungan audit

| Komponen | Kondisi saat audit |
|---|---|
| OS | Windows 10 19045 |
| Python | 3.15.2 (target proyek/Docker: 3.12) |
| Dependensi | Dipasang di venv sementara dari `requirements-dev.txt`: fastapi 0.167.0, SQLAlchemy 2.1.10, langgraph 1.3.2, langgraph-checkpoint-postgres 3.3.0, celery 5.7.0, scikit-learn 1.10.0, pydantic 2.14.4 |
| Node | 24.19.0, npm 11.17.0 |
| Docker | CLI 29.10.1 terpasang; `docker compose` tidak tersedia; tidak ada Engine |
| PostgreSQL | Service 17.12 berjalan di `127.0.0.1:5432` |
| Redis | Tidak berjalan (tidak ada service, port 6379/6380 tidak listen) |
| MinIO | Tidak berjalan |
| Git | Direktori bukan repository Git |

## Ringkasan hasil

**Kode inti lolos pemeriksaan sintaks, import, startup API, registrasi task, migrasi offline, dan render video.** Namun **sistem belum bisa berjalan end-to-end saat ini** karena blocker konfigurasi/infrastruktur, bukan karena kode tidak bisa di-import.

| Pemeriksaan | Hasil |
|---|---|
| Kompilasi Python (`compileall app migrations tests`) | OK — 82 file `app/` |
| Import seluruh modul (`pkgutil.walk_packages(app)`) | OK — 81 modul, 0 gagal |
| Startup FastAPI + OpenAPI | OK — 25 path terdaftar |
| Uvicorn + `GET /health/live` | OK — 200 |
| `GET /health/ready` | 503 — PostgreSQL dan Redis `unavailable` |
| Test suite `python -m pytest -q` | **1 gagal, 28 lulus** |
| Alembic `heads` / `history` | Satu head `0007_phase7_integration`, rantai linear |
| Alembic `upgrade head --sql` (offline) | OK — 80 statement DDL, 450 baris |
| Paritas tabel model vs migrasi | 24/24 tabel model ada di migrasi (selisih hanya `alembic_version`) |
| Registrasi task Celery | 7 task `app.workers.*` terdaftar |
| Pemetaan topik outbox | 8 topik produsen cocok dengan dispatcher relay |
| Sintaks Apps Script (`node --check`) | OK |
| Kecocokan endpoint `Code.gs` vs FastAPI | Semua path yang dipanggil tersedia |
| Auth webhook saat `WEBHOOK_SECRET` kosong | Gagal tertutup (503), bukan bypass |
| Remotion `bundle` + `selectComposition` | OK |
| Remotion `renderMedia` penuh (15 frame, 1080x1920, h264) | OK — MP4 valid, terbaca ffprobe |
| HTTP server renderer: `/health`, 401 tanpa token, `/render` dengan token | OK — 200 + `X-Render-Metadata` |

## Blocker yang membuat sistem belum jalan

1. **Kredensial PostgreSQL tidak cocok.** Login role `pabrik_konten` ke database `pabrik_konten` di `:5432` ditolak (`password authentication failed`). Migrasi belum diterapkan ke database lokal dan `alembic_version` belum bisa dibaca.
2. **`WEBHOOK_SECRET` kosong.** `POST /webhooks/ideas` mengembalikan 503 `"Webhook is not configured"`, sehingga intake dari Google Sheets tidak bisa memulai alur.
3. **Redis tidak berjalan.** Worker Celery, outbox relay, scheduler analytics, dan learning tidak dapat memproses pekerjaan.
4. **MinIO tidak berjalan.** Penyimpanan aset/render Phase 3 tidak tersedia.
5. **Mode layanan default `disabled`.** `CONTENT_INTELLIGENCE_MODE`, `PRODUCTION_MODE`, `DISTRIBUTION_MODE`, `ANALYTICS_MODE`, dan `LEARNING_MODE` tidak diaktifkan di `.env`.
6. **Kredensial provider/platform kosong.** OpenAI, ElevenLabs, TikTok, Meta, dan YouTube belum terisi; publikasi/analytics/live provider tidak bisa dipakai.
7. **Profil brand belum lengkap.** `app/harness/brand_profile.toml` memiliki `approved = true`, tetapi `tone`, `avoid`, `cta_guidance`, dan `quality_rubric` kosong; `brand_guidelines_ready()` bernilai false sehingga Content Intelligence live ditolak (409).
8. **Tidak ada Docker Compose/Engine di mesin ini.** Stack `compose.yaml` (PostgreSQL, Redis, MinIO, renderer, API, worker, outbox) belum bisa dijalankan.

## Temuan kode dan test

### P2 — Perlu diperbaiki

1. **Satu test gagal:** `tests/test_content_intelligence.py::test_mock_provider_is_explicit_and_does_not_invent_sources` mengharapkan teks `"MOCK ONLY"`, sedangkan `app/intelligence/providers/mock.py` memakai `"MOCK OUTPUT"`. Ini mismatch label, bukan kegagalan logika; perbaiki salah satu agar konsisten.
2. **Test memakai SQLite in-memory**, bukan PostgreSQL. Perilaku khusus PostgreSQL (tipe, constraint, transaksi, locking, `skip_locked`, checkpoint LangGraph) tidak tervalidasi oleh suite.
3. **Cakupan test tidak seimbang.** Belum ada test otomatis untuk Production/render, Distribution/TikTok end-to-end, Analytics scheduler/provider, Learning end-to-end, Main Graph/outbox recovery, dan migrasi PostgreSQL.
4. **Renderer kurang validasi input.** `fps`, `width`, dan `height` diteruskan tanpa batas; pemegang token bisa meminta render berukuran ekstrem. Tambahkan batas dan rate limiting.
5. **`node_modules/` tidak ada di `.gitignore`.** Setelah `npm install`, direktori ini menjadi kandidat tidak sengaja ter-commit.
6. **Konfigurasi port membingungkan.** `.env` memakai `DATABASE_URL` ke `localhost:5432`, tetapi `POSTGRES_HOST_PORT=5433`; Compose memetakan PostgreSQL ke 5433. Konfigurasi host-run dan Compose perlu dipisahkan/diberi komentar agar tidak salah target.
7. **Rentang versi dependensi longgar** (`>=`), sementara audit memakai versi terbaru. Untuk reproduksibilitas, pin/lock versi yang sudah diuji.

### P1 — Keamanan (dari audit sebelumnya, masih berlaku)

1. **Satu `WEBHOOK_SECRET` dipakai untuk semua aksi sensitif** (intake, review, publikasi, analytics, learning, operasi). Tidak ada identitas per peran/aktor.
2. **Identitas reviewer tidak diverifikasi kriptografis.** Endpoint Learning membandingkan email dari payload dengan allowlist, tetapi tidak membuktikan pemilik email tersebut.
3. **Compose membuka PostgreSQL/Redis ke semua interface** (tanpa `127.0.0.1`) dan Redis tanpa autentikasi; berisiko bila dijalankan di jaringan.
4. **`.env` memakai kredensial contoh/default** (bukan secret acak), yang juga menjelaskan kegagalan autentikasi saat ini. Ganti dengan secret kuat dan jangan pernah commit `.env`.

## Yang sudah terbukti berjalan

- Seluruh modul `app/` dapat di-import dengan dependensi terpasang; tidak ada error import-time.
- API FastAPI menyala dan melayani `/health/live`; 25 endpoint terdaftar di OpenAPI.
- Auth webhook gagal tertutup saat secret kosong; secret salah ditolak 401.
- Rantai migrasi valid dan dapat menghasilkan SQL offline; seluruh tabel model tercakup.
- Task Celery terdaftar dan topik outbox produsen cocok dengan dispatcher.
- Apps Script lolos pemeriksaan sintaks dan memanggil endpoint yang memang ada.
- Video renderer Remotion terbukti mampu bundle, memilih komposisi, merender MP4, dan mengembalikan metadata melalui HTTP (dengan Chrome dan ffprobe lokal).

## Urutan agar sistem benar-benar dapat dijalankan

1. Perbaiki kredensial PostgreSQL (role/database/password) dan isi `WEBHOOK_SECRET`; jalankan Redis dan MinIO.
2. Jalankan `alembic upgrade head` dan `python -m app.db.setup_checkpoints` pada database target; pastikan `/health/ready` mengembalikan 200.
3. Lengkapi `brand_profile.toml` (tone, avoid, CTA, quality rubric) lalu review `approved`.
4. Aktifkan mode secara bertahap (`mock` lebih dulu bila perlu), isi kredensial provider hanya di `.env`, dan jalankan renderer.
5. Uji alur sandbox: Sheet → intake → script/QC → approval → render → approval → publikasi TikTok → status → analytics → learning. Jangan lanjut tahap berikutnya sebelum tahap sebelumnya lulus.
6. Perbaiki test yang gagal, tambahkan test integrasi PostgreSQL/Main Graph/outbox, dan tutup temuan keamanan P1 (auth per peran, verifikasi reviewer, binding port, Redis auth).

## Batas audit ini

- Migrasi **belum berhasil diterapkan** ke database nyata; validasi migrasi hanya offline (SQL) dan paritas nama tabel.
- Tidak ada uji live provider, TikTok, Meta, YouTube, maupun Google Sheets.
- Tidak ada uji beban, recovery restart, atau multi-brand.
- Docker Compose tidak dijalankan karena Compose/Engine tidak tersedia di mesin audit.

## Kesimpulan

Secara kode, fondasi aplikasi **bisa dijalankan**: import bersih, API menyala, migrasi valid secara offline, task terdaftar, dan renderer terbukti merender video. Namun **kesiapan operasional belum tercapai**: database belum termigrasi, Redis/MinIO mati, secret wajib kosong, seluruh mode live nonaktif, profil brand belum lengkap, dan satu test gagal. Perbaiki blocker konfigurasi/infrastruktur di atas terlebih dahulu sebelum menyatakan sistem siap end-to-end.

Laporan ini hanya dokumentasi di `/docs`; aplikasi tidak membacanya saat runtime.
