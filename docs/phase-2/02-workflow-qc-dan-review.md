# PHASE 2 — Workflow, QC, dan Review

## Urutan pemrosesan

1. Workflow menerima content tervalidasi dari PHASE 1.
2. Research mencari sumber web dan menyimpan brief serta referensi.
3. Fact-check menandai klaim yang tidak didukung.
4. Strategi menentukan angle, tujuan, format, dan pendekatan cerita.
5. Script menghasilkan judul, hook, beat bernarasi, CTA, caption, hashtag, durasi, dan referensi.
6. QC memeriksa struktur, sumber, dukungan klaim, dan batas durasi.
7. Script yang lolos menunggu keputusan manusia di tab Script Review.

LangGraph menahan workflow pada approval sampai keputusan untuk versi script yang benar diterima. Reviewer dapat menyetujui, meminta revisi, atau menolak. Permintaan revisi harus menyertakan feedback.

## QC dan batas revisi

QC memeriksa bahwa semua beat memiliki narasi dan estimasi durasi; jumlah durasi beat harus sama dengan total durasi script. Referensi harus berasal dari sumber riset tersimpan dan klaim yang tidak didukung akan menggagalkan QC. Profil brand menetapkan durasi minimum dan maksimum.

Jumlah revisi otomatis dibatasi tiga kali. Setelah batas tercapai, atau bila proses tidak dapat dilanjutkan dengan aman, workflow diarahkan ke MANUAL_REVIEW. Keputusan review diikat ke script ID dan versinya agar approval versi lama tidak menyetujui draft baru.

## Status yang terlihat

Status PHASE 2 meliputi QUEUED_FOR_PHASE2, RESEARCHING, FACT_CHECKING, STRATEGIZING, SCRIPT_GENERATING, SCRIPT_QC, WAITING_SCRIPT_APPROVAL, SCRIPT_REVISION_REQUESTED, SCRIPT_APPROVED, NEEDS_REVISION, MANUAL_REVIEW, dan FAILED.

Script berstatus MOCK_SCRIPT_APPROVED tidak dapat diteruskan ke PHASE 3. Hanya SCRIPT_APPROVED dari provider live yang memenuhi handoff.
