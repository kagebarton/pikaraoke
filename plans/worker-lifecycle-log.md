# Worker lifecycle: Results log

Append-only. Raw tables and provenance, no verdicts. Each phase entry ends with a **Guessed** line.
Spec: `plans/worker-lifecycle.md`.

## 2026-12-17: spec written (Opus)

Rulings 1-6 from two question rounds with Ken. Baseline on `dev` d8fad277: worker tests
(`test_whisper_worker.py`, `test_pipeline_stem_worker.py`, `test_ctc_align_worker.py`) 76 passed
on the Linux box. No build yet.
