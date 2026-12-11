# Reliability, Observability, dan Deployment

## Recovery dan konsistensi

- Tetapkan status lifecycle lintas modul dan peta transisi yang valid. Perubahan status penting dicatat dengan actor, timestamp, correlation ID, dan referensi error.
- Pulihkan workflow yang terhenti memakai checkpoint, lease, dan outbox. Setelah efek eksternal dengan hasil ambigu, verifikasi status provider atau masuk manual review; jangan mengasumsikan request gagal.
- Validasi kontrak API platform per fitur dan permission. Platform tanpa dukungan/credential yang cukup menampilkan status `NOT_CONFIGURED` atau `UNAVAILABLE`; jangan tampil seolah semua platform siap.
- Jalankan migrasi database secara berurutan dan sediakan strategi untuk checkpoint/state serta task lama selama deployment.

## Observability dan biaya

Gunakan structured logs dan metrik ber-correlation ID untuk workflow, content, subgraph, task, provider/model, tool, retry, waktu antre, durasi, hasil/error, dan estimasi token/biaya. Jangan catat token, URL database penuh, request body, atau teks konten penuh. Sediakan dashboard/ekspor untuk:

- tingkat sukses/gagal end-to-end dan per modul;
- waktu tunggu queue, durasi p50/p95, jumlah retry, dan pekerjaan terminal;
- error/rate-limit provider, hasil render/publish, kelengkapan analytics;
- penggunaan token dan estimasi biaya per provider/workflow bila datanya tersedia.

Tetapkan baseline terlebih dahulu dari workload yang representatif; angka SLO baru disepakati dari pengukuran dan kebutuhan operasi, bukan ditebak dalam implementasi.

## Deployment dan operasi

- Compose tetap menjadi profil deployment container yang dapat dijalankan ulang; konfigurasi environment dan secrets berada di luar image dan tidak masuk repository. Jangan mengunci rencana ke cloud vendor tertentu.
- Sediakan panduan upgrade, backup/restore PostgreSQL dan object storage, checkpoint setup, health checks, rollback aplikasi/migrasi yang aman, rotasi credential, dan prosedur manual review.
- Lakukan uji beban pada batas yang mewakili penggunaan lokal yang disepakati, serta simulasi Redis, PostgreSQL, LLM, storage, dan platform API unavailable.

## Acceptance

Operator dapat mengidentifikasi workflow macet/gagal dan penyebabnya tanpa melihat secret atau konten penuh; deployment baru dapat menjalankan migrasi dan worker secara tertib; restore mempertahankan relasi status dan aset; serta metrik observability menunjukkan biaya dan reliability lintas modul.
