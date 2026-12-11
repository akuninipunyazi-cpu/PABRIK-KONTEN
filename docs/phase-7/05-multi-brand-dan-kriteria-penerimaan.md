# Multi-brand dan Kriteria Penerimaan

## Fondasi multi-brand

Phase 7 menyiapkan pemisahan konteks dan akses, bukan onboarding organisasi atau dashboard multi-tenant penuh.

- Gunakan satu konteks `brand_id` yang tervalidasi untuk workflow, konfigurasi brand, memory/retrieval, review, dan rekomendasi. Brand default berasal dari konfigurasi tepercaya yang sudah ada.
- Periksa model data, queries, worker payload, cache, prompt context, object storage keys, dan logs agar data satu brand tidak dapat dibaca atau dipakai brand lain.
- Permission selalu deny-by-default. Setiap actor/tool hanya dapat mengakses brand yang diberikan; jangan mempercayai `brand_id` dari LLM atau payload Sheets tanpa pemeriksaan backend.
- Pertahankan perilaku satu brand saat migrasi. Jika `brand_id` ditambahkan ke record, tentukan default/backfill dan constraint sebelum migration; jangan membuat data historis tanpa pemilik yang jelas.
- Konfigurasi template, platform, workflow, dan brand profile harus eksplisit per brand bila benar-benar berbeda; jangan mengkloning deployment per brand sebagai jalan pintas.

## Kriteria penerimaan PHASE 7

1. Main Graph dapat menjalankan dan melanjutkan lifecycle keenam modul dengan checkpoint/state terversi dan human approval pada batas yang diwajibkan.
2. API, worker, queue, status database, dan outbox menjaga idempotensi pada retry, restart, dan pengiriman event berulang.
3. Kegagalan provider, worker, database, Redis, storage, dan Sheets terdeteksi; sistem melakukan retry hanya untuk kegagalan yang aman dan sisanya memberi status manual review yang jelas.
4. Permission dan isolasi brand diuji lintas API, tools, background jobs, retrieval, review, serta object storage; akses lintas brand ditolak.
5. Observability mengukur status, latency, retry, provider error, analytics completeness, token/cost tanpa mengeluarkan secret atau body konten penuh.
6. Adopsi MCP didukung keputusan evaluasi terdokumentasi; bila tidak memenuhi kebutuhan, adapter internal tetap menjadi jalur resmi.
7. Profil deployment dan runbook mencakup setup, migrasi, secrets, health, backup/restore, rollback, monitoring, dan penanganan insiden.

## Skenario verifikasi dan handoff

Verifikasi lifecycle sukses dan approval tertunda; restart di tiap batas subgraph; event outbox duplikat; timeout publikasi dengan status provider ambigu; retry maksimum; permission denied; kebocoran brand; API/platform tidak tersedia; database restore; serta pengukuran biaya dan latency. Gunakan fixture terisolasi dan akun/platform sandbox yang disediakan, jangan memakai data pribadi. PHASE 7 siap ditinjau setelah seluruh acceptance di atas lulus dan dokumentasi operator serta konfigurasi deployment diserahkan.
