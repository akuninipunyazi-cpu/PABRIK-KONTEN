# Workflow dan Readiness Gate

## Urutan run

1. Jalankan secara mingguan atau manual dengan `run_id` unik dan operasi idempotent.
2. Muat publikasi dan snapshot tahap `7D`; catat rentang waktu, platform, jumlah eligible, serta alasan data yang dikeluarkan.
3. Hitung analisis deskriptif terlebih dahulu. Kelompokkan hasil per platform dan kategori dengan jumlah sampel, definisi metrik, dan provenance yang jelas.
4. Periksa gate secara terpisah untuk setiap platform. Bila tidak lolos, simpan status `INSUFFICIENT_DATA` dan hasil deskriptif; jangan menjalankan ML.
5. Bila lolos, evaluasi clustering dan prediksi secara terpisah. Kegagalan evaluasi tidak boleh menggagalkan analisis deskriptif atau platform lain.
6. Simpan insight/rekomendasi sebagai draft, lalu tampilkan untuk tinjauan manusia.

## Readiness gate

- Data harus berjumlah minimal 100 publikasi eligible pada platform tersebut, memakai definisi fitur dan target yang konsisten, serta memiliki cakupan snapshot `7D` yang lengkap.
- Clustering menggunakan fitur pra-publikasi yang dinormalisasi. Catat konfigurasi, ukuran tiap cluster, metrik evaluasi yang dipilih, dan apakah hasil dapat dijelaskan. Jangan menyebut cluster sebagai segmen bermakna bila evaluasinya lemah.
- Model prediksi baseline adalah median views pada data latih. Kandidat awal dapat berupa regresi Random Forest, tetapi pilihan model harus tercatat dan tidak dianggap tetap bila library/infrastruktur proyek belum mendukungnya.
- Urutkan data berdasarkan waktu publikasi. Gunakan split kronologis 70/15/15 untuk train/validation/test bila jumlah data memungkinkan; jangan mengacak sehingga data masa depan bocor ke masa lalu. Jika sampel terlalu kecil untuk split yang layak, nyatakan model belum dapat dievaluasi.
- Model hanya `READY` jika MAE pada holdout temporal sekurangnya 10% lebih rendah daripada baseline. Simpan MAE, baseline, ukuran holdout, periode, versi fitur, dan versi model. Jika tidak, tandai gagal/tidak siap dan tetap sajikan deskriptif.
- Model yang lolos gate hanya membantu memeringkat kandidat rekomendasi pada run tersebut; implementasi fase ini tidak mengekspos layanan prediksi umum. Rekomendasi deskriptif tetap tersedia jika model belum siap.
- Rekomendasi per platform dibuat dari kelompok kategori/format/hook dengan minimal tiga publikasi. Sertakan interval bootstrap rata-rata 7D jika sampel cukup; interval tersebut bukan peluang keberhasilan ide baru.

Korelasi adalah indikasi untuk ditinjau, bukan bukti sebab-akibat. Jangan membuat rekomendasi berbasis fitur dengan coverage yang tidak memadai.
