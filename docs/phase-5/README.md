# PHASE 5 — Analytics Engine

**Jenis dokumen:** panduan implementasi Codex/pengembang; bukan bagian runtime Pabrik Konten.

Phase 5 mengambil metrik publikasi yang telah selesai, menyimpan snapshot historis per publikasi, mengolah ringkasan performa, lalu menampilkannya di Google Sheets. Rencana mengikuti [Roadmap](../../Roadmap_AI_Powered_Content_Factory.md) dan [TAD](../../Pabrik_Konten_TAD.docx). Folder `/docs` hanya konteks pengembangan; workflow runtime harus berada di kode aplikasi dan konfigurasi runtime.

## Keputusan fase

- Platform dalam arsitektur: TikTok, Instagram, YouTube Shorts, dan Facebook Reels. Phase 5 tidak menambahkan fitur distribusi; ia mengonsumsi record publikasi Phase 4 dan ID konten platform yang tersedia.
- Implementasikan adapter analytics keempat platform. Operasi pengambilan metrik hanya aktif jika publikasi memiliki ID yang sesuai, akun terhubung, izin dan konfigurasi provider memadai. TikTok adalah jalur operasional pertama karena merupakan adapter distribusi yang tersedia saat ini.
- Jadwalkan snapshot pada 1 jam, 24 jam, 3 hari, dan 7 hari setelah `published_at`. Bila platform belum menyediakan metrik, jangan mengubah nilai yang tidak diketahui menjadi nol.
- PostgreSQL menjadi sumber data; Google Sheets menjadi tampilan dashboard dan detail. Sheet tidak memanggil API media sosial langsung.
- Phase 5 menghasilkan descriptive analytics dan dataset untuk Phase 6. Prediksi, rekomendasi otomatis, perubahan strategi produksi, dan feedback loop tetap di luar fase ini.

## Dokumen

1. [Arsitektur dan data](01-arsitektur.md)
2. [Workflow, metrik, dan dashboard](02-workflow-metrik-dashboard.md)
3. [Konfigurasi, keamanan, dan operasi](03-konfigurasi-dan-operasi.md)
4. [Kriteria penerimaan dan handoff ke Phase 6](04-handoff-ke-phase-6.md)

## Syarat masuk

- Phase 4 menyimpan publikasi berstatus `PUBLISHED`, `published_at`, platform, dan ID publikasi/platform jika provider memberikannya.
- Akun/provider yang akan diuji sudah terhubung dengan scope dan izin analytics yang sesuai. Metrik live hanya dapat dinyatakan berhasil untuk platform yang benar-benar memberi akses.
