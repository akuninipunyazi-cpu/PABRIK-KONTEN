# PHASE 2 — Content Intelligence

**Status:** Implementasi utama tersedia. Generasi live dan alur spreadsheet end-to-end belum dibuktikan.

PHASE 2 mengubah ide tervalidasi menjadi riset, strategi, script, QC, dan keputusan approval manusia. Script berstatus SCRIPT_APPROVED menjadi input PHASE 3. Fase ini tidak membuat video atau memublikasikan konten.

## Panduan dokumen

1. [Arsitektur dan peta file](01-arsitektur.md)
2. [Workflow, QC, dan review](02-workflow-qc-dan-review.md)
3. [Konfigurasi dan validasi](03-konfigurasi-dan-validasi.md)
4. [Kontrak handoff PHASE 3](04-handoff-ke-phase-3.md)

## Letak file implementasi

Kode PHASE 2 mengikuti lapisan aplikasi, jadi tidak dikumpulkan di satu folder bernama phase-2:

- Harness brand context: app/harness/brand_profile.toml dan app/harness/context.py.
- API start dan review: app/api/reviews.py.
- LangGraph orchestration: app/graphs/content_intelligence.py.
- Provider, schema, QC, dan tools: app/intelligence/.
- Persistence dan status: app/services/content_intelligence.py.
- Tabel PostgreSQL: migrations/versions/0002_content_intelligence.py.
- Google Sheets review: integrations/google_sheets/Code.gs.
- Rencana dan handoff: docs/phase-2/.

**Untuk mengubah personalisasi brand, edit app/harness/brand_profile.toml.** Folder docs hanya menjelaskan struktur dan keputusan; aplikasi tidak membaca nilai brand dari sana.
