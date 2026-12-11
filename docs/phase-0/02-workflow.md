# Workflow Produk

## Alur menyeluruh

```mermaid
flowchart LR
  A[Google Sheets: ide] --> B[Validasi & Content ID]
  B -->|valid| C[Riset dan brief]
  B -->|tidak valid| B1[Perbaiki input]
  C --> D[Strategi, hook, naskah]
  D --> E{QC naskah}
  E -->|revisi terbatas| D
  E -->|lolos| F{Persetujuan naskah}
  F -->|revisi| D
  F -->|setuju| G[Production plan & render]
  G --> H{QC video}
  H -->|gagal| G
  H -->|lolos| I{Persetujuan video/publikasi}
  I -->|revisi| G
  I -->|setuju| J[Adapter satu platform]
  J --> K[Publication ID, URL, status]
  K -. fase berikutnya .-> L[Analytics]
  L -. fase berikutnya .-> M[Learning]
  M -. rekomendasi direview .-> A
```

## Status konseptual

TAD memberi lifecycle lebih lengkap: `IDEA_RECEIVED`, `IDEA_VALIDATED`, `RESEARCHING`, `SCRIPT_GENERATED`, `WAITING_SCRIPT_APPROVAL`, `SCRIPT_APPROVED`, `PRODUCING`, `VIDEO_GENERATED`, `WAITING_VIDEO_APPROVAL`, `VIDEO_APPROVED`, `DISTRIBUTING`, `PUBLISHED`, `ANALYZING`, `LEARNING_COMPLETED`; status tambahan `FAILED`, `NEEDS_REVISION`, `MANUAL_REVIEW`, dan `CANCELLED`.

Untuk MVP, gunakan bagian awal lifecycle sampai publikasi. `ANALYZING` dan `LEARNING_COMPLETED` disimpan sebagai tahap roadmap, bukan syarat peluncuran MVP.

## Aturan transisi yang perlu disepakati

- Input tidak valid tidak memulai riset; tandai kesalahan yang dapat diperbaiki.
- Setiap konten mempunyai ID stabil; pengiriman ulang input yang sama tidak membuat workflow duplikat.
- QC otomatis boleh meminta revisi dengan batas percobaan yang dapat dikonfigurasi; setelah batas tercapai, arahkan ke review manusia.
- Approval naskah, video, dan publikasi menjadi keputusan manusia dan tercatat beserta waktu serta pemberi persetujuan.
- Error integrasi dicatat dengan tahap, retry count, dan status; error permanen masuk `MANUAL_REVIEW`.
- Workflow panjang dijalankan sebagai pekerjaan latar belakang setelah webhook memvalidasi dan menyimpan input.

## Batas MVP

Tahap publikasi berakhir pada satu platform yang dipilih setelah pemeriksaan izin dan kelayakan API. Analytics dan Learning mengikuti hubungan feedback pada diagram, tetapi masuk fase pengembangan lanjutan.
