# PHASE 4 — Distribution Engine

**Jenis dokumen:** panduan implementasi Codex/pengembang, bukan bagian runtime Pabrik Konten.

Rencana ini mengikuti PHASE 4 pada [Roadmap](../../Roadmap_AI_Powered_Content_Factory.md) dan modul Distribution Engine pada [TAD](../../Pabrik_Konten_TAD.docx). TAD menyebut beberapa platform; sesuai strategi roadmap, implementasi dimulai dari satu adapter terlebih dahulu.

PHASE 4 menerima video berstatus `VIDEO_APPROVED`, meminta persetujuan manusia untuk publikasi, mengirim video melalui TikTok Content Posting API Direct Post, lalu menyimpan status dan tautan hasilnya. Versi pertama hanya menargetkan satu akun TikTok Zidan Gaming. Penjadwalan, idempotency, pelacakan status, dan riwayat publikasi termasuk ruang lingkup.

## Keputusan dan batas fase

- Manusia menyetujui video dan metadata publikasi sebelum jadwal dieksekusi. LLM tidak boleh memublikasikan atau mengubah metadata secara mandiri.
- `docs/` hanya menjadi sumber panduan pengembangan. Kode aplikasi tidak boleh membaca dokumen Phase 4 untuk menentukan workflow runtime.
- TikTok Direct Post memerlukan app terdaftar, persetujuan scope `video.publish`, otorisasi pemilik akun, dan persetujuan eksplisit untuk setiap kiriman. [Persyaratan Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-get-started)
- TikTok membatasi klien yang belum diaudit ke `SELF_ONLY`. Panduan TikTok juga menyatakan klien Direct Post tidak boleh hanya ditujukan untuk grup internal atau tool pribadi. Karena Pabrik Konten saat ini alat privat, publikasi publik **tidak dapat dijanjikan**; penerimaan publik menunggu keputusan/audit TikTok. [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines)
- Kode Phase 4 boleh disiapkan dan diuji dengan posting privat. Kriteria roadmap untuk publikasi publik belum tercapai sampai TikTok mengaudit dan mengizinkan klien ini.
- TikTok melarang branding promosi atau watermark yang tidak diinginkan pada video. Renderer Phase 3 saat ini menampilkan nama brand; diperlukan varian render yang patuh TikTok sebelum uji Direct Post. [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines)

## Dokumen Phase 4

1. [Arsitektur dan kontrak](01-arsitektur.md)
2. [Workflow, persetujuan, dan status](02-workflow-dan-approval.md)
3. [Konfigurasi dan operasi](03-konfigurasi-dan-operasi.md)
4. [Handoff ke Phase 5](04-handoff-ke-phase-5.md)

## Syarat masuk

- PHASE 3 menghasilkan render final yang lolos QC dan berstatus `VIDEO_APPROVED`.
- Pemilik akun menghubungkan akun TikTok melalui OAuth dan memberikan scope yang disetujui.
- Metadata, opsi privasi, persetujuan publikasi, dan consent TikTok lengkap untuk render yang tepat.
- Kredensial aplikasi TikTok, callback HTTPS, serta kunci enkripsi token tersedia di konfigurasi backend.
