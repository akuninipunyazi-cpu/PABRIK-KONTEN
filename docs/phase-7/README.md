# PHASE 7 - Optimization, Integration & Scaling

Dokumen di folder ini adalah panduan kerja Codex untuk Phase 7. `/docs` hanya dokumentasi perencanaan: aplikasi, worker, Harness, dan workflow runtime tidak boleh membaca atau bergantung padanya.

## Tujuan

Mengintegrasikan enam modul Pabrik Konten secara bertahap, memperkuat Harness dan Loop Engineering, serta menyiapkan operasi yang dapat dipantau dan diskalakan. Pertahankan modular monolith; pecah menjadi layanan terpisah hanya jika bukti beban dan kebutuhan operasi mendukungnya.

## Kondisi repository yang menjadi acuan

- Subgraph ideation, content intelligence, production, distribution, analytics, dan learning sudah memiliki kode terpisah.
- API FastAPI, PostgreSQL, LangGraph checkpoint, Redis/Celery, serta outbox relay sudah tersedia.
- Belum ada Main Graph yang mengorkestrasi enam modul sebagai satu alur. Harness sudah memiliki context, permission, Tool Registry, dan Model Gateway; MCP dan lapisan persistent retrieval/memory belum tersedia sebagai kapabilitas umum.
- Distribusi saat ini memiliki batas dan dukungan platform tertentu. Phase 7 harus memakai kemampuan adapter yang benar-benar tersedia, bukan menganggap semua platform sudah siap.

## Prinsip dan keputusan

- Integrasikan modul melalui shared state yang terversi dan identifier persisten; pekerjaan panjang tetap asynchronous melalui queue/outbox.
- Pertahankan approval manusia pada script, video, rekomendasi Learning, dan publikasi sesuai gate yang berlaku. Integrasi tidak boleh melewati persetujuan atau consent distribusi.
- Siapkan isolasi konteks dan akses multi-brand sebagai fondasi, dengan satu brand aktif sebagai default; onboarding dan dashboard multi-tenant penuh di luar fase ini.
- Gunakan MCP hanya jika evaluasi membuktikan kebutuhan interoperabilitas lintas agent runtime atau pengurangan adapter duplikat. MCP bukan syarat penerimaan.
- Sediakan deployment container dan runbook yang dapat dikonfigurasi tanpa memilih cloud vendor tertentu.

## Dokumen

1. [Main Graph dan integrasi modul](01-main-graph-dan-integrasi-modul.md)
2. [Harness dan Loop Engineering](02-harness-dan-loop-engineering.md)
3. [Background processing dan MCP](03-background-processing-dan-mcp.md)
4. [Reliability, observability, dan deployment](04-reliability-observability-dan-deployment.md)
5. [Multi-brand dan kriteria penerimaan](05-multi-brand-dan-kriteria-penerimaan.md)

## Acuan

Ikuti PHASE 7 pada `Roadmap_AI_Powered_Content_Factory.md` dan prinsip Graph Engineering, Harness Engineering, Loop Engineering, human-in-the-loop, serta modular monolith pada `Pabrik_Konten_TAD.docx`. Jika implementasi aktual berbeda dari inventaris di atas, audit kode terlebih dahulu dan perbarui rencana sebelum mengubah runtime.
