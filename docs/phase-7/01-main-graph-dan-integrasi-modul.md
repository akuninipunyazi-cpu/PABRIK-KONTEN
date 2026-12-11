# Main Graph dan Integrasi Modul

## Tujuan integrasi

Buat Main Graph sebagai pengatur alur lintas modul, bukan pengganti graph yang sudah dimiliki tiap modul. Gunakan subgraph ideation, content intelligence, production, distribution, analytics, dan learning dengan kontrak input/output yang eksplisit.

## Alur dan batas proses

```mermaid
flowchart LR
  I[Google Sheets / Idea Intake] --> V[Ideation Subgraph]
  V --> C[Content Intelligence]
  C --> H1[Human Script Approval]
  H1 --> P[Production Subgraph]
  P --> H2[Human Video Approval]
  H2 --> D[Distribution Subgraph]
  D --> H3[Publication Consent / Approval]
  H3 --> A[Analytics Subgraph]
  A --> L[Learning Subgraph]
  L --> H4[Human Recommendation Review]
  H4 --> I
```

Diagram menunjukkan urutan konseptual. Setiap handoff yang menunggu persetujuan manusia atau pekerjaan panjang harus dapat berhenti dan dilanjutkan; satu request HTTP tidak boleh menunggu seluruh siklus.

## Shared state dan checkpoint

- Shared state berisi hanya `workflow_id`, `content_id`, `idea_id`, status, referensi asset, versi artefak, approval, dan metadata handoff yang diperlukan. Konten besar, kredensial, dan salinan token tidak disimpan dalam state.
- Tetapkan schema/version untuk state dan event. Perubahan kompatibel harus mempertahankan run yang sedang berjalan; perubahan tidak kompatibel memerlukan strategi migrasi checkpoint dan dokumen upgrade.
- Checkpoint memakai PostgreSQL LangGraph yang sudah tersedia. Resume harus menunjuk node/subgraph dan versi artefak yang benar, serta tidak mengulang efek eksternal yang sudah sukses.
- Operasi API dan worker tetap memakai status DB dan outbox sebagai sumber kebenaran untuk enqueue, idempotensi, dan retry.

## Acceptance

Main Graph dapat meneruskan satu content lifecycle melalui keenam modul; memulihkan proses setelah restart; menunggu dan melanjutkan approval; mencegah render, upload, atau publish ganda; serta menunjukkan status dan error pada entitas yang tepat. Distribusi tidak dijalankan sebelum approval dan consent yang berlaku tercatat.
