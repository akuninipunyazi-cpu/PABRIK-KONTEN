# Konfigurasi dan Operasi PHASE 4

## Prasyarat akun dan aplikasi TikTok

1. Buat/daftarkan TikTok Developer App dan aktifkan Content Posting API serta Direct Post.
2. Konfigurasikan callback OAuth publik HTTPS dan minta scope `video.publish`. Pemilik akun harus menyetujui OAuth; gunakan `state` acak sekali pakai untuk mengikat callback ke sesi.
3. Simpan client secret dan kunci enkripsi token di secret manager atau environment backend. Access/refresh token dienkripsi saat disimpan; jangan masukkan ke `.env.example`, database plaintext, prompt, log, atau spreadsheet.
4. Sediakan halaman/Sheet approval yang menampilkan akun kreator, pilihan privacy terbaru, kontrol interaksi, disclosure komersial, dan consent sesuai panduan TikTok. Konfirmasi akun privat hanya wajib untuk uji pada klien yang belum diaudit.
5. Untuk klien yang belum diaudit, batasi uji ke `SELF_ONLY`. Public Direct Post memerlukan audit; tool yang hanya digunakan tim sendiri dapat tidak memenuhi syarat penggunaan TikTok. [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines)
6. Pastikan video TikTok tidak memuat watermark/branding promosi yang melanggar panduan. Render Phase 3 saat ini menampilkan nama brand; siapkan atau sepakati varian platform yang patuh sebelum pengujian kirim.

## Variabel konfigurasi yang direncanakan

Tambahkan dokumentasi untuk nama variabel berikut; secret hanya dicantumkan sebagai nama di `.env.example`:

- `TIKTOK_CLIENT_KEY`
- `TIKTOK_CLIENT_SECRET`
- `TIKTOK_REDIRECT_URI`
- `TIKTOK_TOKEN_ENCRYPTION_KEY`
- `TIKTOK_CLIENT_AUDITED` (default `false`; operator hanya mengaktifkan setelah audit TikTok diterima)
- `TIKTOK_STATUS_POLL_SECONDS`
- `DISTRIBUTION_MODE=disabled|live`

Simpan access token, refresh token, dan expiry token per akun yang terhubung di storage terenkripsi. Jangan menaruh token statis di Sheet atau menganggap access token berlaku selamanya.

## Operasi dan rollout

- Default `DISTRIBUTION_MODE=disabled`; tidak ada pekerjaan yang dapat mengirim media sampai live mode, OAuth, akun, dan publikasi yang disetujui siap.
- Jalankan migrasi database sebelum worker distribusi diaktifkan. Tambahkan worker/scheduler ke Compose sebagai layanan terpisah atau konfigurasi proses yang terdokumentasi; jangan bergantung pada Celery Beat yang belum ada.
- Uji callback OAuth, refresh token, creator info, media validation, Direct Post, status webhook/fetch, duplicate event, dan retry memakai akun uji serta `SELF_ONLY`.
- Pastikan webhook memvalidasi asal/signature sesuai metode resmi TikTok, membatasi ukuran payload, dan menghindari menyimpan data yang tidak dibutuhkan.
- Audit TikTok adalah gerbang eksternal untuk public posting. Dokumen dan status aplikasi harus membedakan “integrasi terpasang”, “uji privat berhasil”, dan “publikasi publik disetujui”.

Referensi API: [Get Started—Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-get-started), [Direct Post Reference](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post), dan [Get Post Status](https://developers.tiktok.com/docs/en/content-posting-api-reference-get-video-status).
