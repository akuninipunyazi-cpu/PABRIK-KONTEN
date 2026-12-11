# Background Processing dan MCP

## Background processing

Redis, Celery, worker, dan outbox relay sudah tersedia. Phase 7 mengintegrasikan job lintas modul dengan pola yang sama, bukan menambah broker atau scheduler kedua.

- Jalankan riset/LLM, rendering, publikasi, pengambilan analytics, batch Learning, dan pekerjaan aset sebagai tugas asynchronous bila durasinya dapat melampaui request API.
- Simpan permintaan job dan perubahan status secara atomik melalui outbox. Setiap job memiliki identifier stabil, payload berisi referensi data, batas retry, timeout/lease, dan error code yang aman.
- Gunakan retry eksponensial hanya untuk error sementara. Validasi, permission, credential invalid, approval yang belum ada, dan hasil publikasi yang tidak diketahui tidak boleh diulang otomatis.
- Tugas dapat diproses ulang tanpa menggandakan artefak atau efek eksternal. Pekerjaan yang gagal terminal tersedia untuk pemeriksaan dan aksi operator yang tercatat.
- Pemisahan queue atau penambahan worker concurrency mengikuti hasil pengukuran; jangan menaikkan parallelism tanpa menguji batas API, memori render, dan locking database.

## Keputusan MCP

MCP tetap opsional. Phase 7 mendokumentasikan kontrak dan melakukan evaluasi kecil hanya bila integrasi tools perlu dibagi lintas lebih dari satu agent runtime atau adapter yang sama mulai digandakan. Pertahankan adapter internal untuk kebutuhan saat ini; adopsi MCP hanya setelah evaluasi menunjukkan autentikasi, permission, observability, dan recovery dapat tetap dipenuhi. MCP tidak boleh menjadi jalur alternatif yang melewati Tool Registry dan Harness.

## Acceptance

Job long-running tidak memblokir API; outbox menjamin dispatch yang dapat dipulihkan; retry idempotent dan bounded; operator dapat melihat status terminal; dan kegagalan satu jenis job tidak menghentikan modul lain.
