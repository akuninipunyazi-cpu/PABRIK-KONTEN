# Audit PHASE 0–7 Pabrik Konten

**Tanggal audit:** 3 Desember 2026  
**Ruang lingkup:** perbandingan kode, konfigurasi, migrasi, integrasi, dan dokumen fase dengan `Pabrik_Konten_TAD.docx` serta `Roadmap_AI_Powered_Content_Factory.md`. Audit ini bersifat statis; tidak membuka `.env`, menjalankan migrasi, atau menghubungi provider/platform.

## Ringkasan

Fondasi dan kode untuk keenam modul TAD sudah tersedia: Ideation, Content Intelligence, Production, Distribution, Analytics, dan Learning. Namun, “seluruh fase selesai” belum sama dengan sistem siap beroperasi end-to-end. Profil brand belum lengkap, mode live default-nya nonaktif, konfigurasi/kredensial provider belum diverifikasi, migrasi dan alur lintas layanan belum dibuktikan di runtime. Karena itu, status keseluruhan adalah **implementasi parsial; kesiapan produksi belum terbukti**.

## Status per fase

| Fase | Temuan terhadap TAD dan roadmap | Status |
|---|---|---|
| **0 – Perencanaan** | PRD, workflow, arsitektur, sheet, dan keputusan MVP terdokumentasi. Namun `docs/phase-0/08-decisions.md` masih menandai brand, audiens, format, platform, provider, pemilik approval, dan target keberhasilan sebagai keputusan terbuka. Profil runtime juga belum lengkap. | **Parsial** |
| **1 – Fondasi** | FastAPI, PostgreSQL models/migrations, Sheets webhook, validasi, idempotensi, outbox, Celery, LangGraph, status, dan Harness dasar tersedia. Test intake dan graph ada, tetapi deployment Apps Script, migrasi/checkpoint PostgreSQL, dan perjalanan ide dari Sheet sampai status kembali belum dibuktikan. | **Kode tersedia; E2E belum terverifikasi** |
| **2 – Content Intelligence** | Ada riset berbantuan web search, sumber, strategi, script terstruktur, QC/revisi terbatas, checkpoint, dan review manusia. Provider live yang terdaftar saat ini OpenAI; mode default `disabled`. Dengan profil brand saat ini, syarat kesiapan brand gagal. Tidak ada bukti run live dari Sheet sampai script disetujui. | **Parsial dan belum siap live** |
| **3 – Production** | Ada planner scene, voice ElevenLabs, subtitle, render Remotion, penyimpanan MinIO, QC dan approval manusia. Remotion menjalankan komposisi terbatas yang disusun dari spesifikasi model; ini bukan generator gambar/video AI umum. Belum terlihat integrasi umum untuk mencari/membuat visual assets sebagaimana pilihan di TAD, selain komposisi/template yang didukung. Seluruh layanan dan kredensial masih perlu validasi runtime. | **Parsial; output live belum dibuktikan** |
| **4 – Distribution** | Adapter TikTok Direct Post, consent/approval, jadwal, retry/status, dan penyimpanan hasil tersedia. Adapter publikasi Instagram, YouTube, dan Facebook belum tersedia; fase ini baru mendukung TikTok. `docs/phase-4/README.md` juga mencatat publikasi publik bergantung pada persetujuan/audit aplikasi TikTok dan kepatuhan konten. | **Sesuai MVP satu platform; belum sesuai cakupan multi-platform TAD** |
| **5 – Analytics** | Adapter pengambilan metrik untuk TikTok, Instagram, YouTube, dan Facebook, snapshot 1h/24h/3d/7d, normalisasi, API agregat, serta tampilan Google Sheets tersedia. Pengambilan live memerlukan akun, scope, token, ID publikasi, dan izin provider. Tidak ada bukti pengambilan data live atau validasi dashboard pada akun nyata. | **Kode tersedia; operasional belum terverifikasi** |
| **6 – Learning** | Ada analitik deskriptif, gate clustering/prediksi per platform, evaluasi temporal melawan baseline, insight/rekomendasi, review, serta jalur intake idempotent. ML mensyaratkan data 7D lengkap dan sedikitnya 100 publikasi eligible per platform; belum ada bukti dataset live memenuhi syarat. Identitas reviewer pada endpoint keputusan juga perlu diperkuat (lihat temuan keamanan). | **Siap secara kode terbatas; hasil produksi belum tersedia** |
| **7 – Integrasi dan skala** | Main Graph memvalidasi state/event terversi dan merutekan pekerjaan ke enam modul; Celery, outbox, checkpoint, metrik operasi, dan recovery dasar tersedia. Graph berfungsi sebagai dispatcher per pekerjaan, bukan satu eksekusi lifecycle penuh otomatis—handoff dan approval tetap dipicu terpisah. Belum ada `brand_id` pada model/migrasi dan belum ada kapabilitas memori/retrieval persisten umum. Acceptance restart, isolasi, restore, beban, dan biaya belum dibuktikan. | **Parsial; acceptance Phase 7 belum lulus** |

## Temuan prioritas

### P1 — Wajib ditangani sebelum membuka layanan di jaringan

1. **Redis tanpa autentikasi dan PostgreSQL terikat ke semua interface host.** Di [compose.yaml](../compose.yaml), port PostgreSQL dan Redis dipetakan tanpa alamat `127.0.0.1`; Redis juga dijalankan tanpa ACL/password. Jika Compose dijalankan pada mesin yang dapat diakses LAN, layanan ini dapat terekspos. Batasi binding lokal untuk development; untuk deployment gunakan jaringan privat, autentikasi Redis, firewall, dan secret yang kuat.
2. **Satu shared secret memberi kewenangan terlalu luas.** `_authorize` memeriksa satu `WEBHOOK_SECRET` yang dipakai intake, review, distribusi/publikasi, analytics, learning, dan operasi. Pemegang secret dapat melewati pemisahan peran untuk tindakan sensitif. Tambahkan identitas pengguna/service, scope per endpoint, otorisasi berbasis peran, rotasi/revokasi, dan rate limiting. Review harus mencatat identitas yang diverifikasi backend, bukan hanya nilai `reviewer` dari request.
3. **Persetujuan Learning dapat memercayai identitas yang dikirim pemanggil.** Endpoint membandingkan `payload.reviewer` dengan allowlist email, tetapi tidak membuktikan bahwa pemanggil benar-benar pemilik email tersebut. Ikat keputusan ke identitas terautentikasi dan jangan jadikan Apps Script atau shared secret sebagai bukti identitas reviewer.

### P1 — Penghambat menjalankan alur nyata

4. **Profil brand belum siap meskipun `approved = true`.** Di [brand_profile.toml](../app/harness/brand_profile.toml), `persona`, `tone`, `storytelling`, `avoid`, `objective`, CTA, dan `quality_rubric` masih kosong. `brand_guidelines_ready()` mensyaratkan nilai inti tersebut; start Content Intelligence live/Production akan ditolak atau masuk `MANUAL_REVIEW`.
5. **Mode layanan default nonaktif.** `CONTENT_INTELLIGENCE_MODE`, `PRODUCTION_MODE`, `DISTRIBUTION_MODE`, `ANALYTICS_MODE`, dan `LEARNING_MODE` default `disabled`. Kredensial/model, OAuth, scope, URL HTTPS publik, konfigurasi storage, dan izin akun perlu disiapkan. `.env` tidak diperiksa, jadi laporan ini tidak menyimpulkan apakah secret sudah terisi/valid.
6. **TikTok publikasi bergantung pada persetujuan platform.** Implementasi hanya TikTok; dokumentasi fase menyatakan aplikasi privat belum tentu memenuhi persyaratan publikasi publik. Konfirmasi status aplikasi dan consent/policy, lalu uji satu publikasi terkendali sebelum menjanjikan go-live.

### P2 — Kelengkapan TAD, reliabilitas, dan bukti

7. **Isolasi multi-brand belum terbentuk.** `brand_id` ada pada konteks/state, tetapi belum ada pada model database/migrasi atau batas query. Saat ini satu brand default; jangan mengklaim isolasi antarbrand atau menerima tenant kedua sebelum migrasi dan authorization scope lintas API/worker/storage.
8. **Memori/persistent retrieval Harness belum ada.** TAD mencantumkan memori dan `memory_documents`; tidak ditemukan model, migrasi, atau retrieval persisten umum. MCP dan pgvector bersifat opsional menurut dokumen, jadi bukan penghambat MVP kecuali dibutuhkan untuk memory/interoperabilitas.
9. **Cakupan testing tidak seimbang.** Test yang tersedia berfokus pada intake, graph ideation, Harness, Content Intelligence, dan TikTok. Belum ada cakupan otomatis yang memadai untuk render/approval Phase 3, scheduler dan provider Analytics, Learning end-to-end, Main Graph, migrasi PostgreSQL, serta recovery lintas worker. Runtime ini tidak menjalankan suite: Python lokal 3.15.2, `pytest` tidak terpasang, dan Docker CLI tidak tersedia pada PATH saat audit; image aplikasi menargetkan Python 3.12.
10. **Dokumen fase tertentu sudah tertinggal dari kode.** `docs/phase-0/09-validation.md` masih mengatakan belum ada implementasi aplikasi; `docs/phase-7/README.md` masih menyebut Main Graph belum ada. Perbarui inventaris/status setelah audit agar dokumen Codex tidak mengarahkan pekerjaan berdasarkan keadaan lama.
11. **Cakupan visual Production dan platform Distribution masih terbatas.** Verifikasi jenis aset visual yang dibutuhkan MVP dan lengkapi asset sourcing/generation bila perlu. Tambahkan adapter publikasi per platform hanya setelah workflow TikTok stabil dan API/provider masing-masing tersedia.

## Yang sudah sesuai secara desain

- Struktur modular monolith dan enam modul utama selaras dengan TAD.
- Ada identitas konten, sumber spreadsheet, status/run history, checkpoint, outbox, migrasi berurutan, serta penyimpanan aset di object storage.
- Persetujuan manusia tetap menjadi gate script, video, rekomendasi, dan publikasi; pemanggilan provider dibatasi lewat backend.
- Snapshot historis mempertahankan tahap observasi; Learning membatasi klaim model dengan kebutuhan sampel dan evaluasi.
- `/docs` dinyatakan sebagai dokumentasi pengembang, bukan konfigurasi/workflow runtime.

## Urutan agar sistem benar-benar dapat dijalankan

1. Selesaikan keputusan Phase 0 dan lengkapi/approve profil brand runtime.
2. Siapkan environment Python 3.12, Docker, secret yang kuat, storage, model, ElevenLabs, serta akun dan OAuth provider yang memang akan dipakai; jangan salin secret ke Sheet/log/repository.
3. Tutup temuan P1: auth per peran/aktor, verifikasi reviewer, port Redis/PostgreSQL, dan kebijakan deployment jaringan.
4. Jalankan migrasi serta setup checkpoint pada database target; pastikan backup/restore dan runbook tersedia.
5. Jalankan uji sandbox berurutan: Sheet → intake → script/QC/approval → render/QC/approval → publikasi TikTok → verifikasi status/URL → snapshot analytics → Learning. Catat setiap gate, status, biaya, kegagalan, dan retry; jangan aktifkan tahap berikutnya sebelum tahap sebelumnya lulus.
6. Lengkapi tests integrasi/recovery untuk seluruh jalur tersebut dan perbarui dokumen fase yang stale. Setelah terkumpul 100+ publikasi 7D eligible per platform, tinjau kesiapan ML; sebelum itu gunakan hasil deskriptif saja.

## Kesimpulan audit

Repository sudah memiliki implementasi nyata untuk sebagian besar kapabilitas Phase 0–7, tetapi bukti saat ini **belum cukup untuk menyatakan seluruh acceptance TAD/roadmap lulus atau sistem siap produksi**. Penghambat pertama adalah profil/configuration live, otorisasi reviewer dan secret, exposure Redis/PostgreSQL, serta belum adanya verifikasi deployment dan end-to-end. Setelah itu, tutup gap multi-brand/memory dan platform sesuai prioritas produk.

Laporan ini hanya dokumentasi audit di `/docs`; aplikasi tidak membaca atau menjalankannya.
