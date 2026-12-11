# Definisi MVP - Draft

## Sasaran

Membuktikan satu jalur produksi yang dapat diulang: Google Sheets - naskah AI - video - approval manusia - publikasi ke satu platform.

## Termasuk

1. Google Sheets sebagai intake dengan validasi dan idempotensi.
2. Backend/API, penyimpanan data, `content_id`, status, dan riwayat proses.
3. Content Intelligence untuk riset, sumber, strategi, naskah, caption, dan QC.
4. Approval naskah oleh manusia.
5. Production plan, voice-over, scene/render, subtitle, dan QC video.
6. Approval video dan publikasi oleh manusia.
7. Satu adapter distribusi yang dipilih setelah validasi izin API.
8. Logging alur, kegagalan, retry terbatas, dan jalur manual review.

## Tidak termasuk MVP awal

- Multi-platform publishing.
- Analytics dashboard dan learning/model prediktif.
- Publikasi otomatis tanpa approval.
- Multi-brand, multi-tenant, dan skalabilitas microservices.
- MCP, pgvector, atau Redis/Celery kecuali validasi membuktikan kebutuhan langsung.

## Kriteria penerimaan

- Ide lengkap dari sheet diterima satu kali, diberi `content_id`, dan dapat ditelusuri.
- Ide tidak lengkap ditandai dengan alasan; pengiriman ulang tidak menduplikasi record.
- Naskah menyertakan sumber yang bisa diperiksa, lulus QC yang disepakati, atau masuk revisi/manual review.
- Naskah dan video harus memiliki approval manusia tercatat sebelum langkah berikutnya.
- Video final memenuhi spesifikasi format yang disetujui, memiliki aset dan status QC terkait `content_id`.
- Publikasi berhasil pada satu platform terpilih; ID, URL, dan status disimpan. Kegagalan tidak menyebabkan duplikasi publikasi.
- Credential tidak tampil pada prompt, log biasa, atau sheet; semua tool memiliki batas izin.

## Gerbang untuk lanjut ke Analytics

MVP dinilai stabil setelah alur ide-ke-publikasi dapat diulang dan kegagalan dapat ditelusuri. Angka ambang keberhasilan dan periode observasi ditetapkan setelah baseline dan volume percobaan diketahui.
