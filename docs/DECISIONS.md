# Decisions

Short records of decisions that are expensive to reverse. Newest last. Add an entry when
you make one; mark an entry "superseded by Dnn" instead of deleting it.

| id | date | decision | why | alternatives rejected |
|---|---|---|---|---|
| D01 | 2026-11-21 | One PostgreSQL database for documents, ACL, lexical and vector search, memory | one transaction boundary for deletion and ACL; fewer moving parts | separate vector store |
| D02 | 2026-11-21 | ACL enforced inside every SQL query (shared visibility join) + composite `(id, workspace_id)` foreign keys | filtering after the query can leak; FKs make cross-workspace rows impossible | Python-side filtering |
| D03 | 2026-11-21 | Korean full-text via whole Hangul runs + character bigrams | PostgreSQL has no Korean parser; no extra dependency | morphological analyzer (not installed) |
| D04 | 2026-11-21 | Store query hashes, ids and scores in logs, never raw text | personal questions must not accumulate in logs | full query logging |
| D05 | 2026-11-21 | Python 3.15 in a project venv (CI on 3.13) | every dependency ships 3.15 wheels; no second interpreter needed | installing 3.13 locally |
| D06 | 2026-11-21 | Local embedding model `intfloat/multilingual-e5-base` (768-d), offline at runtime | text must not leave the machine; fits a 1–2 GB download budget | bge-m3 (≈2.3 GB), external embedding APIs |
| D07 | 2026-11-21 | Fixed tune / holdout split; only holdout numbers are reported | avoid reporting tuned-on numbers | single split |
| D08 | 2026-11-21 | Hybrid RRF k = 60 is the CLI default | keeps exact-term matches at no extra latency, although it is not better than vector-only on this corpus | vector-only default |
| D09 | 2026-11-23 | Abstention decided at the answer step by a sentence-level gate (lexical coverage, or similarity + peak), not by a retrieval cosine cutoff | a cosine cutoff reached only 0.333 abstain accuracy | stricter `min_similarity` (drops correct answers) |
| D10 | 2026-11-23 | Extractive answerer behind an `AnswerModel` protocol; no external LLM | no keys; documents must not be sent out; verifier decides what is returned | external LLM API |
| D11 | 2026-11-23 | Memory: proposals never active; reviewer required by DB CHECK; one active memory per subject; conflicts → `needs_review` | "latest wins" silently overwrites; model output must not become fact | auto-commit with undo |
| D12 | 2026-11-23 | Real-model tests marked `model` and skipped in CI; CI uses `HashEmbedder` | the model is 1.1 GB; SQL / ACL paths do not need it | downloading the model in CI |
| D13 | 2026-12-08 | One database per git worktree (`genesis_wt_<dir>_<hash>`); tests refuse the shared DB | parallel agents collided on fixed schema names (`genesis_test`, `genesis_eval`) | per-worktree schemas in one DB (eval and tests still drop fixed names) |
| D14 | 2026-12-08 | `AGENTS.md` is the single agent rule file; `CLAUDE.md` and `GEMINI.md` import it | one source of truth for Codex, Orca, Claude Code and Gemini | separate rule files per tool |
| D15 | 2026-12-12 | CI compares the committed lexical scores and runs the memory scenarios in `genesis_eval_gate_<run-id>` within `genesis_ci` | regression checks run with local fixtures, no model, and an explicit database distinct from the shared local database | download the model and run the full report generator in CI |
