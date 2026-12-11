# Arsitektur dan Data PHASE 6

## Batas arsitektur

Phase 6 menjadi Learning Subgraph yang berjalan setelah analytics Phase 5 menyediakan snapshot. Alur yang direncanakan:

```mermaid
flowchart LR
  P[Publications + 7D snapshots] --> S[Scheduled or manual run]
  S --> Q[Queue / worker]
  Q --> L[Learning Subgraph]
  L --> H[Harness context and tool policy]
  L --> F[Feature extraction and descriptive analysis]
  F --> G{Per-platform data gate}
  G -->|eligible| M[Clustering and temporal model evaluation]
  G -->|not eligible| D[Descriptive insights only]
  M --> R[Insights and draft recommendations]
  D --> R
  R --> A[Human review in Google Sheets]
  A --> I[Existing idea intake on acceptance]
```

Nama queue dan scheduler mengikuti infrastruktur aktif; diagram ini menunjukkan batas tanggung jawab, bukan menambah layanan baru secara otomatis.

## Dataset dan fitur

- Sumber utama: publikasi, konten/ide terkait, dan snapshot Phase 5 yang memiliki platform, waktu pengukuran, tahap, nilai metrik, kelengkapan, dan provenance.
- Bentuk satu baris training per publikasi-platform. Gunakan snapshot `7D` untuk label views; jangan mencampur snapshot dari tahap atau platform berbeda.
- Fitur hanya boleh memakai informasi yang tersedia sebelum publikasi: kategori, format, hook type yang diklasifikasikan dari hook script pada render yang dipublikasikan, durasi, serta hari/jam publikasi. Jangan masukkan metrik pascapublikasi, approval outcome, atau ID sebagai fitur.
- Keluarkan data uji/mock, duplikat publikasi, snapshot tidak lengkap, dan metrik dengan provenance yang tidak dapat dipercaya; simpan alasan eksklusi untuk audit.

## Persistensi yang direncanakan

Gunakan `learning_insights` dari TAD untuk insight beserta periode, platform, kategori, jenis, confidence, rekomendasi, dan waktu pembuatan. Tambahkan tabel run, recommendation, atau metadata model hanya bila belum ada padanan runtime. Simpan status, versi pipeline/model, jumlah data, metrik evaluasi, dan referensi sumber agar hasil dapat ditelusuri. Jangan mengubah skema sebelum memeriksa model dan migrasi yang sudah ada.

Harness memberi Learning Agent akses baca ke analytics dan konteks brand yang relevan, serta izin menulis draft insight/rekomendasi. Agent tidak boleh mengubah aset yang sudah disetujui atau memanggil tool produksi/publikasi. Script mock/test tidak boleh menjadi sumber fitur atau insight.
