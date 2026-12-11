# PHASE 2 — Arsitektur Content Intelligence

## Tujuan dan batas

PHASE 2 mengubah ide tervalidasi menjadi research brief, strategi, hook, script terstruktur, hasil quality control (QC), dan keputusan approval manusia. Fase ini tidak membuat audio/video final, tidak menerbitkan konten, dan tidak mengambil analytics.

Alur utama: ide tervalidasi → riset web → research brief → fact-check → strategi → script → QC dan revisi terbatas → approval manusia.

## Peta file implementasi

| Bagian | Lokasi | Tanggung jawab |
|---|---|---|
| Runtime brand profile | [app/harness/brand_profile.toml](../../app/harness/brand_profile.toml) | Konteks brand yang dapat diedit dan status persetujuan |
| Harness context | [app/harness/context.py](../../app/harness/context.py) | Membaca, memvalidasi, dan memasukkan profil yang disetujui ke konteks agent |
| Provider interface | [app/intelligence/providers/base.py](../../app/intelligence/providers/base.py) | Kontrak provider dan error provider |
| Mock provider | [app/intelligence/providers/mock.py](../../app/intelligence/providers/mock.py) | Fixture lokal yang tidak boleh menjadi handoff produksi |
| OpenAI provider | [app/intelligence/providers/openai_responses.py](../../app/intelligence/providers/openai_responses.py) | Structured Outputs dan web search |
| Provider facade | [app/intelligence/providers/__init__.py](../../app/intelligence/providers/__init__.py) | Factory dan ekspor interface provider |
| Schemas dan QC | [app/intelligence/schemas.py](../../app/intelligence/schemas.py), [qc.py](../../app/intelligence/qc.py) | Kontrak output dan aturan QC deterministik |
| Tool registry | [app/intelligence/tools.py](../../app/intelligence/tools.py) | Tool riset, strategi, script, dan QC dengan izin per role |
| LangGraph | [app/graphs/content_intelligence.py](../../app/graphs/content_intelligence.py) | Urutan node, retry, interrupt approval, dan resume |
| Persistence | [app/services/content_intelligence.py](../../app/services/content_intelligence.py) | Penyimpanan riset, sumber, strategi, script, QC, approval, dan status |
| API review | [app/api/reviews.py](../../app/api/reviews.py) | Memulai workflow dan menerima keputusan reviewer |
| Google Sheets | [integrations/google_sheets/Code.gs](../../integrations/google_sheets/Code.gs) | Memulai PHASE 2 dan mengirim review dari tab Script Review |
| Database migration | [migrations/versions/0002_content_intelligence.py](../../migrations/versions/0002_content_intelligence.py) | Tabel dan relasi data PHASE 2 |

Kode tetap dikelompokkan menurut tanggung jawab aplikasi: API, graph, service/persistence, provider, dan harness. Dengan demikian, kode satu fase tidak perlu disalin ke satu folder besar.

## Penyimpanan dan integrasi model

PostgreSQL menyimpan research brief, sumber, strategi, versi script, QC, agent run, approval, dan status history. Setiap artefak terhubung ke content yang sama.

Provider live menggunakan OpenAI Responses API dengan web search dan output terstruktur. API key dibaca backend dari environment; ia tidak masuk ke spreadsheet atau prompt. Mode default adalah disabled. Mock hanya untuk pengembangan dan tidak dapat memenuhi handoff PHASE 3.

Tool dipanggil oleh node LangGraph yang tetap dan diperiksa melalui permission registry. Agent tidak memiliki akses publikasi pada fase ini.
