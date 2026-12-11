# PHASE 3 — Production Engine

**Runtime status:** implementasi live tersedia; produksi belum dapat dimulai sampai profil brand dan kredensial provider diisi.

PHASE 3 menerima hanya naskah live berstatus `SCRIPT_APPROVED`. Model AI bertindak sebagai author komposisi Remotion: model merancang isi visual tiap scene, penempatan teks dan bentuk, palet, animasi, serta transisi dalam spesifikasi terstruktur. Runtime Remotion mengubah rancangan itu menjadi MP4 vertikal bersama audio dan subtitle. Sistem memeriksa hasil lalu menunggu approval manusia melalui tab Google Sheets `Video Review`. PHASE 3 tidak menerbitkan video dan tidak menjalankan JSX bebas dari model.

Dokumen dalam `docs/` adalah panduan Codex/pengembang. Aplikasi tidak membaca direktori ini saat runtime.

## Dokumen

1. [Arsitektur dan peta kode](01-arsitektur.md)
2. [Workflow, status, dan approval](02-workflow-dan-review.md)
3. [Konfigurasi dan operasi lokal](03-konfigurasi.md)
4. [Handoff dan batas fase](04-handoff.md)

## Syarat penggunaan

- Isi dan setujui `app/harness/brand_profile.toml`; implementasi berhenti jika field wajib belum lengkap.
- Remotion terpasang sebagai dependency runtime di `video-renderer/`, bukan plugin model. OpenAI mengarang spesifikasi scene yang dibatasi schema; tool harness memvalidasi dan menyerahkannya ke Remotion untuk dibuat menjadi video.
- Konfigurasikan OpenAI untuk authoring komposisi scene, ElevenLabs untuk voice-over, MinIO untuk penyimpanan, serta token internal renderer.
- Migrasi database berjalan melalui layanan `migrate` pada Docker Compose.
- Apps Script harus memakai endpoint API publik HTTPS. `MINIO_PUBLIC_ENDPOINT` juga harus dapat dibuka dari browser reviewer.
