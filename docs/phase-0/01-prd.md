# Product Requirement Document - Draft

**Produk:** Pabrik Konten / AI-Powered Content Factory  
**Status:** Draft PHASE 0; keputusan produk belum disetujui.

## Ringkasan

Sistem dirancang untuk mengelola siklus konten dari input ide sampai publikasi, lalu menggunakan data performa untuk memberi masukan bagi ide berikutnya. Roadmap menetapkan MVP yang menekankan input Google Sheets, pembuatan naskah dengan AI, produksi video, persetujuan manusia, dan publikasi ke satu platform.

## Masalah dan tujuan

Tujuan yang dinyatakan TAD/Roadmap adalah mengurangi pekerjaan produksi yang berulang dan menghubungkan proses ideasi, pembuatan, distribusi, serta pembelajaran dalam alur yang dapat dilacak. PHASE 0 perlu memastikan kebutuhan nyata tim dan sasaran awal sebelum fitur dibangun.

## Pengguna dan konteks

| Peran | Kebutuhan awal | Status |
|---|---|---|
| Pemilik/editor konten | Menentukan strategi dan menyetujui hasil | Perlu konfirmasi |
| Kontributor ide/domain expert | Memasukkan ide dan pengetahuan domain | Sesuai TAD; perlu konfirmasi |
| Operator produksi/distribusi | Meninjau video dan publikasi | Perlu konfirmasi |
| Admin sistem | Mengelola integrasi, credential, dan akses | Usulan operasional |

## Alur pengguna MVP

1. Kontributor memasukkan ide dan konteks ke Google Sheets.
2. Backend menerima, memvalidasi, dan mengaitkan input dengan `content_id`.
3. Content Intelligence meneliti topik dan menyiapkan naskah, sumber, caption, serta metadata.
4. Editor menyetujui atau meminta revisi naskah.
5. Production Engine menghasilkan video dan laporan pemeriksaan.
6. Editor menyetujui video dan publikasi.
7. Distribution Engine menerbitkan ke satu platform yang dipilih dan menyimpan hasilnya.

## Kebutuhan inti

- Input ide terstruktur dan identitas konten konsisten dari awal sampai publikasi.
- Workflow memiliki status, riwayat keputusan, dan jalur revisi/kegagalan.
- Sumber riset dapat ditelusuri; sistem tidak boleh mengarang sumber atau klaim.
- Publikasi tidak dapat dilakukan tanpa persetujuan manusia.
- Agent hanya menggunakan tool yang diizinkan; credential tidak diberikan kepada model.
- Hasil AI, media, dan status approval dapat ditautkan ke content yang sama.

## Keputusan produk yang harus diisi

Target pengguna, niche awal, tujuan konten, bahasa, brand voice, durasi, format/aspect ratio, aturan sumber, kapasitas review, platform pertama, dan ukuran keberhasilan belum disebutkan dalam TAD/Roadmap. Daftarnya ada di [log keputusan](08-decisions.md).

## Ukuran keberhasilan

Tetapkan baseline dan target kuantitatif setelah proses kerja saat ini diketahui. Ukuran awal yang disarankan: keberhasilan intake ide, waktu ide-ke-naskah, rating kualitas naskah oleh manusia, keberhasilan render, keberhasilan publikasi, dan waktu penyelesaian workflow. Jangan mengklaim peningkatan engagement tanpa rancangan evaluasi dan pembanding yang memadai.
