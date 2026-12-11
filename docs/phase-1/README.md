# Rencana PHASE 1 - Core Foundation & Harness Engineering

**Status:** Implementasi awal tersedia, termasuk sinkronisasi status workflow kembali ke Sheets; full runtime validation masih menunggu dependency dan Docker lokal.  
**Acuan:** [Roadmap proyek](../../Roadmap_AI_Powered_Content_Factory.md), [TAD](../../Pabrik_Konten_TAD.docx), dan [handoff PHASE 0](../phase-0/10-phase-1-handoff.md).

## Tujuan dan batas fase

Membangun fondasi yang menerima satu ide dari Google Sheets, memvalidasi dan menyimpannya, membuat identitas konten, memulai workflow LangGraph yang dapat dilanjutkan, dan mengembalikan status yang bisa ditelusuri.

PHASE 1 tidak membangun riset/generasi script, render video, publikasi, analytics, atau learning. Agent hanya menjalankan alur penerimaan ide yang deterministik. Keputusan niche, brand, format video, dan platform publikasi tidak menghambat intake generik; platform belum digunakan untuk aksi publikasi.

## Paket kerja berurutan

### 1. Persiapan repository dan runtime

- Tetapkan aplikasi sebagai modular monolith Python + FastAPI.
- Gunakan Python 3.12 di Docker sebagai baseline runtime proyek; pin dependency dan catat versi.
- Buat Docker Compose untuk `api`, PostgreSQL 17, Redis, dan Celery worker. Gunakan health check dan named volume untuk data lokal.
- Siapkan `.env.example` tanpa nilai rahasia, konfigurasi settings terpusat, logging terstruktur, dan endpoint health/readiness.
- Buat `AGENTS.md` berisi bahasa default, struktur kode, kebijakan rahasia, batas agent/tool, dan alur pengembangan sesuai TAD.

**Hasil:** layanan lokal dapat dinyalakan dengan satu perintah dan konfigurasi lokal tidak tersimpan ke Git.

### 2. Data model dan migrasi

Buat migrasi PostgreSQL untuk tabel inti yang disebut roadmap: `content_ideas`, `contents`, `scripts`, `content_assets`, dan `publications`. Phase ini hanya mengisi alur ide; tabel script/aset/publikasi disiapkan minimal untuk relasi dan tidak menjalankan fitur fase berikutnya.

Tambahkan dukungan workflow minimum dari TAD: `workflow_runs`, `status_history`, serta transactional outbox untuk menjamin pekerjaan yang tersimpan dapat dikirim ke Redis setelah commit. Simpan checkpoint LangGraph memakai Postgres checkpointer. Jangan menyimpan file video/audio di database.

**Identitas:** `content_ideas.id` adalah UUID ide database; `contents.id` adalah UUID Content ID; `Idea ID` adalah referensi sheet; `sheet_row_id` menyimpan sumber spreadsheet/tab/baris; `workflow_id`/`thread_id` mengidentifikasi eksekusi graph. Terapkan foreign key, unique constraint, timestamp, dan indeks untuk identitas sumber/status.

**Hasil:** migrasi dapat diterapkan ulang secara konsisten; ide dapat ditautkan ke content dan workflow tanpa duplikasi.

### 3. Google Sheets intake dan API

Tetapkan kontrak sheet dari PHASE 0: `Idea ID`, `Content Idea`, `Category`, `Target Audience`, `Domain Knowledge`, `Platform`, `Status`, `Content ID`, dan `Processing Note`. Input `READY` memulai pengiriman; kolom keluaran dikelola sistem. `Platform` tetap opsional selama PHASE 1 karena belum ada integrasi publikasi.

Buat `POST /webhooks/ideas` dengan payload TAD: `sheet_id`, `row_id`, `idea`, `category`, `target_audience`, dan `domain_knowledge` opsional. Tambahkan `idea_id` opsional agar referensi manusia dari sheet tidak hilang. Autentikasi memakai `X-Webhook-Secret` yang dibaca backend dari environment dan Apps Script dari Script Properties.

Endpoint memvalidasi request, menyimpan ide dan run awal dalam transaksi, menulis outbox event, lalu merespons cepat dengan `202 Accepted`, `content_id`, `workflow_id`, dan status. Celery worker mengirim tugas ke graph melalui Redis. Payload identik dari baris sumber yang sama mengembalikan identitas yang sudah ada; payload yang berubah untuk sumber yang sama ditolak sebagai konflik dan perlu dikirim melalui revisi yang eksplisit. Kegagalan enqueue diulang dari outbox, bukan dengan membuat ide baru.

Gunakan installable edit trigger Apps Script, bukan simple trigger, karena integrasi memerlukan panggilan HTTP eksternal. Script mengirim hanya saat kolom Status berubah menjadi `READY`; setelah mendapat respons backend, script memperbarui Status, Content ID, dan Processing Note. Trigger time-driven memeriksa status `IDEA_RECEIVED` setiap menit dan menyinkronkan hasil graph dari endpoint status yang terautentikasi. Backend tetap menjadi sumber status yang otoritatif.

**Hasil:** request valid/invalid memiliki respons dan status yang konsisten; retry tidak menggandakan record atau workflow.

### 4. Harness Engineering dasar

- **Context:** sediakan konfigurasi brand/audiens sebagai data yang dapat diisi nanti; jangan mengarang isi brand saat masih belum diputuskan.
- **Tool Registry:** daftarkan hanya tool intake dan lookup yang dibutuhkan; tool memvalidasi input dan mengembalikan hasil terstruktur.
- **Permission System:** default deny; webhook tidak memiliki izin publikasi, dan model tidak pernah menerima credential.
- **Model Gateway:** buat interface provider-neutral dan konfigurasi tanpa memilih provider LLM atau melakukan panggilan model pada Phase 1.
- **Logging/observability:** catat `content_id`, `workflow_id`, tahap, durasi, retry, dan error teredaksi; jangan log secret atau payload sensitif.

**Hasil:** batas kewenangan diterapkan oleh kode backend dan aktivitas intake/workflow dapat diaudit.

### 5. Initial LangGraph workflow

Bangun graph awal dengan state minimum: `content_id`, `idea_id`, `source_row_key`, `status`, dan `error_code`. Node memvalidasi ide, menetapkan `IDEA_VALIDATED` atau `NEEDS_REVISION`, dan menulis status history. Gunakan checkpoint PostgreSQL dan `thread_id` yang stabil per workflow. Retry memakai idempotency key yang sama dan tidak membuat content baru.

Approval script/video dan pemanggilan agent riset belum masuk fase ini. Graph harus menyediakan titik perluasan, tanpa mengaktifkan publikasi atau LLM.

**Hasil:** ide dapat diproses, dihentikan saat error, dan dilanjutkan dari checkpoint tanpa kehilangan identitas.

### 6. Integrasi, operasional, dan serah terima

Jalankan slice end-to-end di lingkungan lokal: baris sheet uji -> Apps Script -> FastAPI -> PostgreSQL/outbox -> Redis/Celery -> LangGraph checkpoint -> status kembali ke sheet. Dokumentasikan perintah setup, migrasi, operasi, backup lokal, retry, dan pemulihan error.

## Kontrak status dan API

Status awal yang dipakai dari lifecycle TAD: `IDEA_RECEIVED`, `IDEA_VALIDATED`, `NEEDS_REVISION`, `FAILED`, `MANUAL_REVIEW`, dan `CANCELLED`. Status lain seperti `RESEARCHING`, `SCRIPT_GENERATED`, `PRODUCING`, dan `PUBLISHED` disediakan untuk fase berikutnya dan tidak dicapai oleh graph Phase 1.

- `202 Accepted`: ide dan workflow diterima; respons berisi Content ID, workflow ID, dan status awal.
- `401 Unauthorized`: secret tidak valid/tidak ada.
- `422 Unprocessable Entity`: payload atau kolom wajib tidak valid; tidak ada workflow dibuat.
- Duplikat payload identik: respons idempotent dengan ID/status yang sama.
- Payload berbeda pada kunci sumber yang sama: `409 Conflict`; data yang sudah diterima tidak ditimpa diam-diam.
- `GET /webhooks/contents/{content_id}/status` memakai `X-Webhook-Secret` yang sama dan mengembalikan status konten/workflow serta kode error teredaksi; Apps Script memakainya untuk sinkronisasi status akhir.

## Kriteria selesai

1. Docker Compose menjalankan API, PostgreSQL, Redis, dan worker dengan health check yang berhasil.
2. Migrasi membuat struktur inti dan constraint sumber idempotensi.
3. Webhook menolak autentikasi/payload salah, menerima input valid, dan mengembalikan identitas yang stabil.
4. Dua pengiriman identik untuk satu baris membuat tepat satu ide dan satu workflow; dua baris sumber berbeda menghasilkan record berbeda.
5. Worker membaca outbox, menjalankan graph, dan menyimpan checkpoint/status di PostgreSQL.
6. Apps Script installable trigger menulis status dan Content ID tanpa memasukkan secret ke source code atau log.
7. `AGENTS.md`, `.env.example`, setup lokal, keputusan data/API, dan panduan recovery tersedia.

## Rencana verifikasi

- Unit: validasi field, normalisasi identitas sheet, status transition, permission default-deny, redaksi log.
- Integrasi: constraint/migrasi PostgreSQL, transaksi outbox, enqueuing Redis, retry worker, checkpoint LangGraph.
- API: validasi secret, payload wajib/opsional, 202, 401, 409, 422, dan idempotensi.
- End-to-end: satu ide valid dari sheet uji sampai status final intake; input invalid, webhook duplikat, worker berhenti, lalu dilanjutkan.
- Google integration test hanya memakai spreadsheet uji setelah akun dan akses diberikan. Jangan memublikasikan atau memanggil layanan berbayar pada fase ini.

## Dependensi dan risiko

- PHASE 0 belum menetapkan niche/brand/platform; hal itu tidak menghalangi intake tetapi harus selesai sebelum fase yang membutuhkan konteks tersebut.
- Pemeriksaan PHASE 0 menemukan PostgreSQL 17 aktif, tetapi autentikasi SQL belum disiapkan; FastAPI, driver PostgreSQL, Docker, dan akses FFmpeg belum tersedia/terkonfirmasi pada environment. FFmpeg bukan prasyarat PHASE 1 dan ditangani sebelum PHASE 3.
- Google Sheets memerlukan akun uji dan izin Apps Script; credential tidak dimasukkan ke repository.
- Redis + Celery dipilih sebagai queue minimal untuk memenuhi pola enqueue TAD. Periksa bahwa worker/outbox tidak dapat membuat workflow ganda ketika Redis atau worker gagal.
- Tabel `approvals`, `agent_runs`, analytics, pgvector, dan object storage penuh dapat ditambahkan pada fase yang memerlukannya; jangan mengaktifkan fitur tersebut lebih awal tanpa kebutuhan.

## Serah terima ke PHASE 2

PHASE 2 dapat dimulai setelah intake stabil dan dapat diaudit. Status/Content ID, context boundary, model gateway interface, source attribution fields, serta checkpoint workflow menjadi kontrak untuk Research, Fact-Checking, Strategy, dan Script Agents. Tidak ada script atau konten terbit yang dihasilkan oleh PHASE 1.
