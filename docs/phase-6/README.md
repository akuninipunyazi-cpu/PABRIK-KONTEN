# PHASE 6 — Learning & Optimization

Dokumen ini adalah panduan perencanaan untuk Codex. Isinya tidak menjadi bagian dari runtime; aplikasi tidak boleh membaca `docs/` untuk menjalankan workflow.

## Tujuan

Mengolah riwayat publikasi dan snapshot analytics Phase 5 menjadi insight yang dapat ditinjau manusia. Mulai dari analisis deskriptif. Clustering dan prediksi hanya diaktifkan per platform setelah data serta evaluasinya memenuhi gate.

## Keputusan perencanaan

- Satu unit observasi adalah satu publikasi dengan snapshot metrik tahap `7D` yang lengkap. Target supervised learning adalah jumlah `views` pada tahap tersebut.
- Minimum untuk mempertimbangkan clustering atau model adalah 100 publikasi eligible per platform. Ini gate awal, bukan jaminan model layak.
- Evaluasi prediksi memakai pemisahan temporal. Model hanya berstatus siap jika MAE holdout setidaknya 10% lebih rendah daripada baseline median sederhana. Jika gagal, sistem tetap memberi analisis deskriptif dan alasan kegagalan.
- Insight dan rekomendasi masuk ke Google Sheets untuk tinjauan manusia. Rekomendasi yang diterima membuat tepat satu ide melalui jalur intake Google Sheets yang sudah ada; rekomendasi yang ditolak tidak membuat ide.
- Tidak ada perubahan otomatis pada brand, strategi, naskah, approval, jadwal, atau publikasi.

## Isi dokumen

1. [Arsitektur dan data](01-arsitektur-dan-data.md)
2. [Workflow dan readiness gate](02-workflow-dan-readiness-gate.md)
3. [Rekomendasi dan feedback loop](03-rekomendasi-dan-feedback-loop.md)
4. [Konfigurasi dan operasi](04-konfigurasi-dan-operasi.md)
5. [Kriteria penerimaan dan evaluasi](05-kriteria-dan-evaluasi.md)

## Acuan

Selaraskan implementasi dengan `Roadmap_AI_Powered_Content_Factory.md`, Learning Subgraph dan Harness pada `Pabrik_Konten_TAD.docx`, serta kontrak data dan snapshot dari Phase 5. Jika dokumen perencanaan berbeda dari TAD atau kontrak runtime yang sudah disepakati, tandai perbedaannya sebelum mengubah kode.
