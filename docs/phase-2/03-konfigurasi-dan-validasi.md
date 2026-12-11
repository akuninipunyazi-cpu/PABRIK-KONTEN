# PHASE 2 — Konfigurasi dan Validasi

## Profil brand Harness

Sumber runtime brand berada di [app/harness/brand_profile.toml](../../app/harness/brand_profile.toml). Isi identitas, niche, audiens, bahasa, tone, larangan, format, durasi, CTA, dan rubrik kualitas di sana. Jangan menaruh profil brand di .env; .env hanya untuk konfigurasi layanan dan kredensial.

Setelah nilai wajib lengkap dan ditinjau, ubah approval.approved menjadi true. Harness hanya meneruskan profil lengkap yang disetujui ke agent. Perubahan file perlu ikut terbawa ke container; bangun ulang image dengan docker compose up --build.

## Provider live

Untuk generasi nyata, atur CONTENT_INTELLIGENCE_MODE=live, OPENAI_API_KEY, OPENAI_MODEL, dan konfigurasi API lain di .env lokal. Pilih model yang aktif pada akun dan mendukung Responses API, web search, serta Structured Outputs. Jangan mencatat atau membagikan nilai API key. Setiap panggilan live dapat menggunakan kuota atau menimbulkan biaya akun.

Dengan mode disabled workflow tidak membuat konten. Mode mock digunakan hanya untuk pengembangan lokal. Mode live gagal tertutup bila provider atau profil brand belum siap.

## Gerbang validasi

- Unit checks: validasi schema, atribusi sumber, permission, QC, dan aturan revisi.
- Integrasi: PostgreSQL migration/persistence, checkpoint, approval, outbox, Redis, dan worker.
- Uji spreadsheet: satu ide uji diproses sampai hasil review tersinkron kembali.
- Uji live: jalankan satu ide non-sensitif melalui provider yang disetujui, simpan batas penggunaan, dan pastikan sumber serta hasilnya dapat diperiksa manusia.

Jangan menyatakan PHASE 2 selesai sebelum alur uji live berakhir pada keputusan manusia dan versi script yang tepat tersimpan sebagai SCRIPT_APPROVED.
