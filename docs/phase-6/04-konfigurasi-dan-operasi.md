# Konfigurasi dan Operasi

## Pengaktifan bertahap

- `LEARNING_MODE=disabled|live` mengendalikan apakah subgraph berjalan; nilai default harus aman dan eksplisit. Gunakan mode live hanya setelah akses data, scheduler/worker, penyimpanan, dan review sheet siap.
- Pisahkan konfigurasi jadwal, platform yang dianalisis, ukuran batch, readiness threshold, split temporal, baseline, dan batas biaya. Validasi nilai saat aplikasi mulai.
- Ambang awal perencanaan: 100 publikasi eligible per platform dan peningkatan MAE holdout minimal 10% terhadap baseline. Jadikan nilai tersebut konfigurasi tervalidasi agar dapat ditinjau; perubahan ambang harus terdokumentasi.
- Jangan menyimpan token Sheets, kredensial platform, atau secret pada file planning maupun spreadsheet. Gunakan mekanisme secret yang dipakai repository.
- `LEARNING_REVIEWER_EMAILS` adalah daftar email reviewer berizin, dipisahkan koma. Tanpa allowlist ini backend menolak keputusan review.
- API manual: `POST /webhooks/learning/runs` (dapat dipanggil dari menu Google Sheets). Lihat status dengan `GET /webhooks/learning/runs/{run_id}`. Menu refresh memperbarui tab `Learning Insights` dan `Learning Recommendations`.

## Status yang disarankan

- Run: `QUEUED`, `RUNNING`, `COMPLETED`, `INSUFFICIENT_DATA`, `FAILED`.
- Evaluasi model: `NOT_EVALUATED`, `INSUFFICIENT_DATA`, `EVALUATION_FAILED`, `READY`.
- Rekomendasi: `PENDING_REVIEW`, `ACCEPTED`, `REJECTED`.

Nama final harus mengikuti enum dan pola status yang sudah ada pada runtime; hindari status ganda yang menyampaikan arti sama.

## Operasi dan keamanan

Catat `run_id`, platform, rentang data, jumlah eligible/excluded, gate, versi pipeline, hasil evaluasi, serta error terstruktur. Hindari logging isi ide sensitif, token, dan URL database. Batasi akses sheet; validasi keputusan dan identitas reviewer di backend, bukan hanya Apps Script. Sediakan retry idempotent, timeout, serta cara menghentikan run.

Jangan menambahkan referensi `docs/` ke kode, prompt runtime, konfigurasi aplikasi, atau workflow LangGraph.
