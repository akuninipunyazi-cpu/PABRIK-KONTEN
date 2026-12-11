# Harness dan Loop Engineering

## Harness Engineering

- Inventarisasi context, permissions, Tool Registry, Model Gateway, brand profile, dan logging yang sudah ada. Konsolidasikan kontrak tool lintas subgraph tanpa menghapus adapter khusus platform.
- Tambahkan context resolver yang memilih brand berdasarkan konteks terotorisasi. Default tetap satu brand yang sudah dikonfigurasi; tenant/brand ID tidak boleh berasal langsung dari prompt atau input yang belum diverifikasi.
- Namespacing memory/retrieval harus memisahkan brand dan akses. Simpan hanya data yang dibutuhkan; sediakan provenance, kontrol retensi, serta jalur penghapusan. Mulai dengan PostgreSQL; aktifkan pgvector hanya jika use case retrieval dan evaluasinya membenarkan dependensi tersebut.
- Model Gateway mencatat provider/model, durasi, hasil, dan estimasi penggunaan/biaya tanpa merekam secret, prompt sensitif, atau body request penuh. Provider fallback mengikuti konfigurasi dan tidak boleh mengubah output yang sudah disetujui.

## Loop Engineering

- Terapkan retry terbatas dengan backoff untuk error sementara; jangan retry error validasi, permission, approval, atau hasil eksternal yang statusnya tidak diketahui.
- Setelah timeout saat upload/publish, verifikasi status platform sebelum mencoba ulang. Jika status tidak dapat dipastikan, arahkan ke manual review agar tidak membuat efek eksternal ganda.
- Quality evaluation menggunakan kriteria per artefak: QC script, QC video, status publikasi, kelengkapan analytics, dan readiness Learning. Simpan hasil beserta versi evaluator.
- Feedback Analytics/Learning menghasilkan insight atau rekomendasi untuk review manusia. Hasil review tidak otomatis mengubah brand, script, strategi, atau konfigurasi produksi.

## Acceptance

Permission diuji deny-by-default untuk setiap tool; context brand tidak bocor antar-run; retry idempotent dan bounded; hasil yang menunggu manusia dapat dilanjutkan; serta log menyediakan correlation ID dan metrik tanpa membocorkan data sensitif.
