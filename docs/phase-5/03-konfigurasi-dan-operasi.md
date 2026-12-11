# Konfigurasi, Keamanan, dan Operasi PHASE 5

## Konfigurasi

Tambahkan konfigurasi bertipe di `app/config/settings.py` dan dokumentasikan nama tanpa nilai rahasia pada `.env.example`. Nama final mengikuti konvensi uppercase environment variables:

- `ANALYTICS_MODE=disabled|live` (default `disabled`)
- `ANALYTICS_SNAPSHOT_STAGES=1h,24h,3d,7d`
- `ANALYTICS_RETRY_MAX_ATTEMPTS` dan batas backoff
- Credential, refresh token, account/channel/page ID serta scope provider di konfigurasi/token store terproteksi masing-masing platform.

Daftar nama credential per provider ditetapkan saat implementasi berdasarkan flow OAuth provider yang dipilih. Jangan menaruh token di Google Sheets, Apps Script properties, prompt LLM, log, atau `.env.example`. Token OAuth disimpan terenkripsi seperti pola koneksi TikTok Phase 4; secret aplikasi tetap di environment/secret manager backend. Tetapkan expiry/refresh dan mekanisme reconnect per platform.

Persyaratan koneksi yang perlu disiapkan operator:

- TikTok: otorisasi ulang dengan scope baca `video.list` untuk melengkapi scope posting yang ada; hanya baca video milik akun yang terhubung.
- Instagram: akun Professional, aset media yang dapat diinspeksi, dan izin Meta yang sesuai.
- YouTube: OAuth pemilik kanal dengan akses YouTube Analytics API dan video ID yang dipetakan ke publikasi.
- Facebook: Page/Reel yang dikelola akun terhubung dan izin insights Graph API yang diperlukan.

Hubungkan TikTok dari menu **Pabrik Konten → Hubungkan akun TikTok** setelah mengisi client key/secret dan redirect URI. OAuth meminta scope `video.publish` serta `video.list`; jika aplikasi developer belum memperoleh izin TikTok, adapter akan melaporkan status yang perlu ditindaklanjuti. Koneksi TikTok dapat dilakukan ketika analytics live diaktifkan walaupun `DISTRIBUTION_MODE` tetap `disabled`.

Instagram, YouTube, dan Facebook access/refresh token diperoleh melalui OAuth dan consent screen resmi masing-masing provider, kemudian didaftarkan melalui endpoint backend terlindungi `POST /webhooks/analytics/accounts` dengan header `X-Webhook-Secret`. Body berisi `platform`, `account_id`, `access_token`, optional `refresh_token`, optional ISO `token_expires_at`, dan `scopes`. Endpoint menyimpan token terenkripsi dan tidak pernah mengembalikannya. Jalankan hanya melalui HTTPS; jangan menempel token ke spreadsheet atau menyimpan body request di shell history/log. Status koneksi aman dapat dibaca dari `GET /webhooks/analytics/accounts`.

Dashboard dan detail yang dipakai Apps Script tersedia melalui `GET /webhooks/analytics/dashboard` dan `GET /webhooks/analytics/details`. Apps Script memperbarui tab otomatis bersama sinkronisasi terjadwal yang sudah ada; operator dapat memilih **Pabrik Konten → Segarkan Dashboard Analytics** untuk refresh manual.

Izin dan ketersediaan metrik dapat berubah menurut akun, negara, produk API, versi endpoint, dan persetujuan aplikasi. Integrasi yang dibuat tidak boleh mengklaim akses live sampai smoke test akun nyata berhasil.

## Operasi dan rollout

1. Default `ANALYTICS_MODE=disabled`; tidak ada polling provider sebelum migrasi, token, scope, dan akun disiapkan.
2. Tambahkan migrasi snapshot dan pekerjaan analytics, lalu jalankan upgrade database sebelum worker versi baru digunakan.
3. Jalankan scheduler dengan dispatcher/outbox yang sudah ada atau proses terpisah terdokumentasi; hindari mengandalkan Celery Beat yang belum aktif. Klaim pekerjaan secara atomik agar beberapa relay/worker tidak menjadwalkan tahap ganda.
4. Mulai dari TikTok dengan satu publikasi uji dan scope `video.list`; aktifkan adapter lain satu per satu setelah akun dan akses API masing-masing tervalidasi.
5. Pantau jumlah job per status, umur retry, error code, latency provider, rate limit, dan snapshot per platform/tahap. Log correlation ID internal dan kode aman, bukan token, URL credential, raw request/response, atau isi konten yang tidak dibutuhkan.
6. Jika terjadi outage, hentikan polling provider terkait tanpa menghentikan dashboard dan konektor lain. Backlog diproses kembali dengan rate limit sesuai provider.

Retensi snapshot harus memenuhi kebijakan platform dan kebutuhan audit. Khusus YouTube API, tinjau kebijakan penyimpanan metadata dan kewajiban refresh/penghapusan sebelum menetapkan retensi operasional. [YouTube Analytics data model/policy notes](https://developers.google.com/youtube/analytics/data_model)

## Batas keamanan

- Tidak mengumpulkan profil penonton atau data personal; hanya metrik agregat yang diperlukan roadmap.
- Tidak mengirim publication ID/token ke LLM; scheduler dan adapter berjalan secara deterministik dengan izin analytics terbatas.
- Jangan menghapus snapshot historis saat refresh; snapshot adalah data observasi tiap tahap dan tidak boleh ditimpa silang waktu.
- Provider yang belum terkonfigurasi atau menolak akses harus tampak sebagai status operasional, bukan keberhasilan palsu.
