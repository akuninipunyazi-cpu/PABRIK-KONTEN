# Rekomendasi dan Feedback Loop

## Antrian review

Tampilkan rekomendasi pada Google Sheets dengan kolom minimum:

`Recommendation ID`, `Run ID`, `Created At`, `Platform`, `Category`, `Suggested Idea`, `Audience`, `Rationale`, `Evidence`, `Sample Size`, `Analysis Period`, `Model/Rule Version`, `Confidence`, `Caveats`, `Decision`, `Reviewer`, `Reviewed At`, `Resulting Content ID`, `Processing Status`.

Rationale harus menyebut data pendukung dan keterbatasannya. Pisahkan confidence dari skor performa; jangan menampilkan prediksi sebagai jaminan views.

## Keputusan manusia dan intake

- Rekomendasi baru berstatus `PENDING_REVIEW`; ia bukan ide yang siap diproduksi.
- Saat diterima, kirim rekomendasi lewat endpoint/backend terautentikasi ke jalur intake ide yang sama dengan Google Sheets. Sertakan `recommendation_id` sebagai kunci idempotensi agar retry tidak menggandakan ide.
- Transisi keputusan dan pembuatan/tautan ide harus atomik atau menggunakan outbox agar kegagalan parsial bisa dipulihkan dengan aman.
- Saat ditolak, simpan reviewer, waktu, dan alasan bila disediakan; jangan membuat `ContentIdea`.
- Ide hasil penerimaan mengikuti validasi, approval, dan workflow produksi yang sudah ada. Penerimaan rekomendasi tidak menyetujui naskah atau publikasi.
- Keputusan terminal tidak boleh diam-diam ditimpa. Perubahan keputusan memerlukan aksi eksplisit yang tercatat.
- Backend hanya menerima reviewer yang tercantum pada allowlist `LEARNING_REVIEWER_EMAILS`; email reviewer harus tersedia dari akun Google yang membuat keputusan.

## Pembelajaran dari keputusan

Simpan acceptance/rejection sebagai feedback untuk analisis berikutnya, dengan waktu dan konteks rekomendasi. Jangan memperlakukan penerimaan sebagai bukti bahwa performa akan meningkat. Klaim dampak memerlukan evaluasi terkontrol dan pembandingan yang sesuai.
