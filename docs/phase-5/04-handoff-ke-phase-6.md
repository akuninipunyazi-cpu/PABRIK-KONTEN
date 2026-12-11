# Kriteria Penerimaan dan Handoff ke PHASE 6

## Kriteria masuk

- Phase 4 mencatat setiap publication dengan relasi ke content/render, platform, status akhir, waktu publikasi, dan ID/URL provider bila tersedia.
- Akun analytics telah dihubungkan dan scope baca yang dibutuhkan tersedia untuk platform yang akan diuji.
- Migrasi, worker, outbox/dispatcher, dan mode analytics `disabled` tersedia sebelum koneksi live diaktifkan.

## Kriteria selesai Phase 5

- Scheduler membuat tahap snapshot 1h, 24h, 3d, dan 7d berdasarkan waktu `published_at`; duplicate dispatch/retry tidak membuat snapshot ganda.
- Adapter tersedia untuk TikTok, Instagram, YouTube Shorts, dan Facebook Reels. Untuk setiap platform yang sudah memiliki akun, izin, publikasi, dan ID yang diperlukan, metrik yang didukung berhasil diambil serta dipetakan bersama provenance.
- Snapshot terhubung ke publication record, mempertahankan histori, membedakan angka nol dari metrik tidak tersedia, dan tidak menyamakan definisi lintas provider tanpa keterangan.
- Kegagalan sementara dicoba ulang secara terbatas; kesalahan izin/konfigurasi dan status provider yang tidak mendukung terlihat serta dapat ditindaklanjuti. Secret dan payload sensitif tidak terekspos di log maupun Sheet.
- Dashboard Google Sheets menampilkan ringkasan dan detail snapshot dari backend, termasuk top-performing content, tren, kategori, platform, dan engagement rate internal jika data cukup.
- Uji integrasi live membuktikan pengambilan dan penyimpanan sekurangnya satu publikasi pada setiap platform yang diklaim aktif. Platform yang belum punya akses nyata dilaporkan `NOT_CONFIGURED`/`UNAVAILABLE`, bukan lulus live.

## Skenario validasi

- Unit: normalisasi field provider, unit watch time, null versus zero, retention segments, engagement rate internal, dan error classification.
- Workflow/database: publikasi belum selesai, identifier hilang, jadwal tahap, worker ganda, unique stage, retry setelah timeout/rate limit, permission denial, respons parsial, dan adapter nonaktif.
- Integrasi: migrasi dari database Phase 4; mock API setiap provider untuk menguji kontrak tanpa token sungguhan; smoke test opt-in dengan akun uji; Apps Script/dashboard membaca proyeksi aman dan tidak mengubah data historis.

## Handoff ke Phase 6

Phase 6 menerima dataset snapshot dengan `content_id`, `publication_id`, platform, tahap/waktu observasi, metrik terstandardisasi, provenance, dan status kelengkapan. Dataset harus menjelaskan bahwa engagement rate adalah rumus internal dan bahwa metrik antarplatform mungkin memiliki definisi berbeda.

Phase 5 tidak membuat prediksi, cluster, rekomendasi, ide baru, atau perubahan strategi produksi. Phase 6 dapat membangun analisis deskriptif dan rekomendasi di atas data ini setelah kualitas serta cakupan historisnya dinilai; keputusan produksi tetap memerlukan review sesuai roadmap/TAD.
