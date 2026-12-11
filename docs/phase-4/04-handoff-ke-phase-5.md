# Handoff PHASE 4 ke PHASE 5

## Syarat masuk PHASE 4

- Video dari PHASE 3 lolos QC, memiliki aset MP4 final, dan status render/content adalah `VIDEO_APPROVED`.
- Pemilik akun TikTok telah melakukan OAuth dengan izin yang diperlukan.
- Reviewer menyetujui render spesifik, caption, privacy, waktu jadwal, opsi interaksi, disclosure, dan consent.

## Output yang disediakan ke PHASE 5

Setiap percobaan distribusi menghasilkan record publikasi dengan:

- `content_id`, `render_id`, render version, dan platform.
- TikTok `publish_id`, `publication_id`/post ID jika tersedia, serta publication URL jika diberikan.
- Status publikasi, waktu yang dijadwalkan, waktu penyelesaian platform, jumlah percobaan, dan kode error aman.
- Caption, privacy level, dan metadata persetujuan yang diperlukan untuk audit.

PHASE 4 berhenti setelah status publikasi dikonfirmasi atau diarahkan ke pemeriksaan manual. Pengumpulan views, likes, comments, shares, retention, snapshot berkala, serta dashboard performa adalah PHASE 5. Status `PUBLISHED` tidak berarti data analytics sudah tersedia.

## Kriteria selesai

- Video `VIDEO_APPROVED` dapat dijadwalkan dan memerlukan persetujuan/consent eksplisit sebelum dikirim.
- Backend mengirim Direct Post ke akun TikTok yang terotorisasi, mencatat ID publikasi, memeriksa status final, dan mencegah pengiriman ganda.
- Sheet menampilkan status, URL/ID, jadwal, dan catatan aman.
- Pengujian `SELF_ONLY` berhasil sebelum akses publik. Kriteria publikasi publik roadmap dianggap belum selesai sampai TikTok menyetujui audit klien; bila audit ditolak karena penggunaan internal, fase tidak boleh melaporkan public Direct Post sebagai fitur berhasil.

Phase 5 mengonsumsi publication ID/URL dan waktu publikasi sebagai kunci awal pengambilan analytics, tanpa mengubah approval maupun metadata publikasi yang sudah diaudit.
