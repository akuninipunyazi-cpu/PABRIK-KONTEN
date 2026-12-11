# Kriteria Penerimaan dan Evaluasi

## Prasyarat dari Phase 5

- Publikasi dan snapshot analytics tersimpan dengan platform, tahap pengukuran, timestamp, provenance, dan indikator kelengkapan.
- Snapshot `7D` dapat dipilih konsisten per publikasi-platform; data uji/mock dapat diidentifikasi dan dikeluarkan.
- Tersedia jalur Google Sheets dan backend intake ide yang dapat dipanggil ulang secara idempotent.

## Kriteria Phase 6

1. Run deskriptif menyimpan periode, platform, jumlah data, metrik, provenance, dan insight yang dapat ditelusuri ke data sumber.
2. Setiap platform dievaluasi sendiri. Di bawah 100 baris eligible, ML tidak dijalankan dan alasan kesiapan rendah terlihat.
3. Prediksi memakai fitur pra-publikasi, target views `7D`, split temporal, dan baseline yang terdokumentasi. Model tidak `READY` kecuali memenuhi peningkatan MAE minimum 10% pada holdout.
4. Rekomendasi menampilkan bukti, sample size, confidence, versi, serta caveat dan menunggu review manusia.
5. Penerimaan menghasilkan tepat satu ide melalui intake yang ada; penolakan tidak menghasilkan ide. Retry dan duplikasi tidak menggandakan hasil.
6. Tidak ada jalur otomatis dari insight menuju perubahan brand/strategi, produksi, approval, atau publikasi.
7. Kegagalan satu platform/model tetap menyimpan hasil deskriptif dan tidak menghentikan platform lain.

## Skenario verifikasi implementasi

Uji data di bawah ambang; dataset yang lolos ambang tetapi kandidat model kalah dari baseline; dataset kronologis untuk membuktikan tidak ada leakage; snapshot duplikat/tidak lengkap; kegagalan worker dan retry; review accept/reject; request accept berulang; serta ketidaktersediaan Sheets. Gunakan fixture terisolasi dan jangan menguji terhadap database, spreadsheet, atau akun pribadi.

## Handoff

Phase 6 dianggap siap untuk ditinjau ketika analisis deskriptif, gate per platform, audit trail, sheet review, serta jalur keputusan idempotent tersedia. Model prediksi boleh tetap nonaktif bila data atau evaluasinya belum memadai. Insight observasional tidak membuktikan peningkatan performa; pengujian dampak memerlukan eksperimen yang dirancang tersendiri.
