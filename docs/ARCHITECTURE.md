# GENESIS — Architecture (v0.3: retrieval, grounded answers, memory)

> Scope: workspace ACL, versioned document ingest with hash dedupe, two-phase deletion,
> lexical (PostgreSQL FTS), vector (pgvector + local e5 model) and hybrid (RRF) retrieval
> with retrieval snapshots, grounded answers with a claim-level citation verifier and an
> abstain gate, an approval-based memory lifecycle, and an offline evaluation harness.
> **Not in this version:** HTTP API, UI, an LLM answer provider, Markdown export,
> authentication. See [ROADMAP.md](ROADMAP.md) and [STATUS.md](STATUS.md).

## 1. Pipeline (what exists today)

```text
explicitly chosen .md/.txt files  (CLI `import` or `seed-demo` fixtures only)
        │
        ▼
 ACL check: principal must be owner/editor of the target workspace
        │
 normalize (NFC, BOM, CRLF→LF, trailing spaces)  →  sha256
        │
 secret / PII scan  ── match ──► 'rejected' (log only; content never stored)
        │
 source = (workspace, canonical_uri)
        │
 same hash as current version? ── yes ──► 'unchanged' (log only)
        │ no
 document_versions (version_no n+1, full normalized content)
        │
 heading-aware chunking (exact char offsets into the version content)
        │
 chunks.fts = tsvector(title, weight A) || tsvector(body, weight B)
        │
 embed_pending: "passage: <title>\n<chunk>" → multilingual-e5-base (local, offline)
        │        → chunk_embeddings(vector(768), model_id, model_version)
        ▼
 search(principal, workspace, query, strategy = lexical | vector | hybrid)
   lexical: chunks.fts @@ tsquery, ts_rank
   vector : chunk_embeddings.embedding <=> embed("query: …")  (HNSW, cosine)
   hybrid : RRF(k=60) over top-50 lexical + top-50 vector (vector candidates below
            min_similarity dropped first)
   every SQL path joins the same visibility block:
            ⋈ documents(current version, not deleted)
            ⋈ sources(consent granted)
            ⋈ workspace_memberships(principal)   ← ACL inside the query
            WHERE workspace_id = :workspace
   log → retrieval_runs(query hash, strategy, model, params)
         + retrieval_snapshots(rank, chunk, lexical_rank, vector_rank, similarity)
```

Deletion is two-phase: `request_document_deletion` sets `deleted_at`, unlinks memory
sources and enqueues a `deletion_jobs` row in one transaction (the document is
unsearchable from that commit), then `process_deletion_jobs` purges embeddings,
retrieval snapshot rows, answer citations, chunks and all stored versions and keeps a
title-less tombstone. The user's original file is never touched.

## 2. Data model (migrations `0001`–`0004`)

| table | purpose | invariants enforced in schema |
|---|---|---|
| `principals` | acting identities (no auth yet) | unique handle |
| `workspaces` | `personal` / `business` spaces | `classification` CHECK |
| `workspace_memberships` | role per principal per workspace | role ∈ owner/editor/viewer |
| `sources` | one chosen file per (workspace, canonical_uri) | unique per workspace, `consent_state` |
| `documents` | logical document, `current_version_id`, `deleted_at` | ≤1 live document per source (partial unique index); `(source_id, workspace_id)` composite FK ⇒ a document can't point at another workspace's source |
| `document_versions` | immutable versions with normalized `content` + hash | composite FK `(document_id, workspace_id)` |
| `chunks` | `text == content[char_start:char_end]`, `fts` tsvector | composite FK `(version_id, workspace_id)`; GIN on `fts` |
| `import_logs` | every attempt: created / new_version / unchanged / rejected | — |
| `deletion_jobs` | scope, status, counts in `detail` | status CHECK |
| `retrieval_runs` | query **hash** only, result chunk ids, latency | raw query text not stored |
| `evaluations` | per-query scores per eval run and strategy | — |
| `chunk_embeddings` (0002) | `vector(768)`, `model_id`, `model_version`, HNSW cosine index | PK (chunk, model); composite FK `(chunk_id, workspace_id)` → chunks, cascade |
| `retrieval_snapshots` (0002) | per result: rank, chunk/doc/version ids, score, lexical & vector rank, similarity | FK to `retrieval_runs`; ids and scores only |

`workspace_id` is denormalized onto versions, chunks and embeddings and tied together by
composite foreign keys, so the workspace filter in search can never disagree with the
document's real workspace.

| `answer_runs` (0003) | one row per answer: query hash, retrieval run, model id, status `answered`/`abstained`, `abstain_reason`, claim counts, gate values | reason ∈ forbidden / no_results / insufficient_evidence / citation_mismatch; no answer text |
| `answer_citations` (0003) | verified citations: chunk, document, version, `char_start`/`char_end` | FK to `answer_runs` |
| `memory_items` (0004) | type, `subject_key`, statement, status, revision, confidence label, proposer kind, reviewer, `expires_at` | type ∈ stable_preference / project_decision / working_context; `active` requires `reviewed_by`+`reviewed_at`; `working_context` requires `expires_at`; ≤1 `active` per (workspace, subject) via partial unique index |
| `memory_versions` (0004) | audit trail: seq, revision, statement, status, change kind, editor, note | append-only by the API |
| `memory_sources` (0004) | memory → source document links | composite FKs to `memory_items` and `documents(id, workspace_id)` |

`deletion_jobs.resource_type` also accepts `memory` (0004).

Deliberately not created: a `queries` table. Raw question text is not stored anywhere;
`retrieval_runs.query_hash` and `answer_runs.query_hash` hold sha256 only.

## 3. Lexical search design

* PostgreSQL has no Korean parser. Every Hangul run is indexed whole **plus** its
  character bigrams (`검색은` → `검색은 검색 색은`); query words are reduced to bigrams.
  This makes particles (은/는/을/를) mostly harmless at the cost of some false positives.
* Latin tokens go through the `english` configuration (stemming + stopwords); Hangul
  through `simple`. The two tsqueries are OR-combined (`||`); ranking is `ts_rank`
  with the title weighted A and body B.
* Query tokens are restricted to `[a-z0-9]+` and Hangul syllables before they reach
  `to_tsquery`, and are passed as SQL literals via `psycopg.sql.Literal`.

## 3b. Vector and hybrid design

* Model: `intfloat/multilingual-e5-base` (768-d, normalized), e5 prefixes `query:` /
  `passage:`; passages are `title + chunk text`. Loaded from `.models/` with
  `HF_HUB_OFFLINE=1` and `local_files_only=True` — runtime has no network path.
* Only chunks of the current version of live documents are embedded (`embed_pending`);
  old versions keep their embeddings for history but are invisible through the
  visibility joins, and are removed with the document by the deletion job.
* HNSW + WHERE filters can return fewer than k rows, so the vector query runs with
  `SET LOCAL hnsw.iterative_scan = 'relaxed_order'` and re-sorts by similarity.
* Hybrid fuses two lists that are each ACL-filtered in SQL; fusion cannot widen access.
* `min_similarity` is the only tuned parameter (tune split, grid 0.70–0.90).

## 3c. Grounded answers and abstention (`genesis/answer.py`)

```text
answer(principal, workspace, question)
  search (hybrid when an embedder is given, else lexical), top 5 chunks
  forbidden?            → abstained, reason forbidden
  no hits?              → abstained, reason no_results
  split chunks into sentence units (+ heading context), score each unit:
      lex_coverage  share of question terms in the unit
      similarity    cosine(question, unit)      (embedder only)
      peak          similarity − median similarity of all units
  Gate passes a unit if lex_coverage ≥ 0.6, or similarity ≥ 0.82 and peak ≥ 0.04
  instruction-like units ("ignore previous instructions" …) are dropped and noted
  no unit left?         → abstained, reason insufficient_evidence
  AnswerModel.draft(question, units) → draft claims with quote + chunk + offsets
  CitationVerifier re-reads each cited chunk from the DB through the ACL joins:
      chunk was in the evidence set; quote is an exact span of the chunk text;
      offsets match; numbers in the claim ⊆ numbers in the quote;
      claim/quote term overlap ≥ 0.6; quote is not instruction-like
  no claim survives?    → abstained, reason citation_mismatch
  else                  → answered (claims + citations + limitations)
  log → answer_runs + answer_citations (ids, offsets, counts; never text)
```

* `AnswerModel` is a `Protocol`. Implementations today: `ExtractiveModel`
  (`extractive-v1`, picks gated sentences, no LLM) and `ScriptedModel` (deterministic
  fake for tests). An LLM provider would plug in here; the verifier still decides what
  is returned, so a model cannot add an unsupported claim.
* Gate values were picked on the **tune** split from an 80-point grid
  (`genesis/answer_eval.py`); results are reported on **holdout**.

## 3d. Memory lifecycle (`genesis/memory.py`)

```text
propose(type, subject_key, statement, sources)   status proposed (never active)
   refuses: sensitive/personal types, secret-looking text, instruction-like text,
            sources from another workspace, non-editors, a project decision without
            a source, a model proposal without a source, working context TTL > 90 days
review(approve)    approve → active, or needs_review if the subject already has an
                   active memory (no "latest wins"); reject → rejected
resolve(keep_id)   a person picks the winner of a needs_review conflict
edit               new revision + version row (active edits stay reviewed)
archive / delete   delete is a hard delete + a completed deletion_jobs row
expire_due         marks past-TTL items expired; recall also hides them at read time
on_document_deleted  unlinks sources; a memory left without sources → needs_review
recall / history / pending   read paths with the ACL inside SQL
```

Every state change writes a `memory_versions` row. There is no CLI or UI for memory
yet; the API is exercised by `tests/test_memory.py` and `genesis/memory_eval.py`.

## 4. Threat model (MVP scope)

| threat | control in v0.3 | gap / next |
|---|---|---|
| Personal ↔ Business leakage | membership join + workspace predicate inside the search SQL; composite FKs; tests incl. bypassing the Python pre-check | PostgreSQL RLS with a non-superuser app role |
| Lost membership still reading | role re-checked on every call, no caches | caches must key on (principal, ACL version) when added |
| Deleted data still retrievable | `deleted_at IS NULL` + current-version join on every retriever; job purges embeddings, snapshots, chunks, versions | caches/backups once they exist; backup retention notice |
| Text leaving the machine via embeddings | local model only, offline mode, no API keys exist | pin model revision in config; checksum weights |
| Cross-workspace nearest neighbours | vector query has the same membership join + `workspace_id` predicate; composite FK on embeddings; tests incl. bypassing the Python pre-check | — |
| Secrets / PII ingested | regex guard rejects the whole file before storage | regexes are heuristic; add allowlist review step |
| Raw personal questions in logs | `retrieval_runs` stores sha256 only | salted hash if query-set inference becomes a concern |
| Prompt injection inside documents | documents are data; instruction-like sentences are excluded from evidence and rejected by the citation verifier; memory refuses instruction-like statements; fixture `vendor-email-prompt-injection-sample.md` is tested | re-test when an LLM provider is added |
| Model-proposed memory becoming fact | proposals are never active; DB CHECK requires a reviewer for `active`; conflicts go to `needs_review` | review UI |
| Silent bulk ingestion | only explicitly passed paths; `.md/.txt` only, ≤2 MB, no symlinks | consent UI per source |
| Impersonation | **none**: `--as` is trusted | real auth before any network exposure |

## 5. Data access, retention and deletion policy

* Only files a user explicitly passes are read. No crawling, no external accounts, no
  external embedding or LLM API calls (the e5 model runs locally, offline).
* Stored: normalized text of each version, chunk text, tsvector, chunk embeddings, import logs, query hashes, retrieval snapshots (ids + scores only), answer runs and citations (ids + offsets), approved memory items and their version history.
* Deletion removes the document from search at request commit; the job then deletes all
  chunks and versions. Logs keep the canonical URI and hash (not content) for audit.
* Backups: none are configured by this project. If the operator backs up the database,
  deleted content survives in backups until they expire — document this to users.

## 6. Evaluation

`eval/queries.v1.jsonl` — 50 queries: 15 single-fact, 10 multi-document, 10 temporal,
10 cross-lingual (KR question ↔ EN document and vice versa), 5 abstain (no evidence or
no permission). Relevance is document-level (`expected_sources` = canonical URIs) because
chunk ids change on re-import. Metrics: Recall@5, MRR@10, NDCG@10, abstain accuracy at
retrieval level (status ≠ ok), cross-workspace leaks, latency p50/p95.

Each query has a fixed `split` (stratified by category: 25 `tune`, 25 `holdout`). The
only tuned knob, `min_similarity`, is chosen on `tune` (objective: mean of Recall@5 on
answerable queries and 1/0 abstain correctness); headline numbers are on `holdout`.

`python -m genesis eval` rebuilds schema `genesis_eval` (in the database selected by
`GENESIS_DATABASE_URL`) from scratch each run and writes three reports:

* `reports/retrieval-comparison.{md,json}` — lexical / vector / hybrid on tune and holdout.
* `reports/answer-eval.{md,json}` — gated vs ungated answers, per category, and a
  verifier stress test (4 corruptions per answer: unsupported number, quote not in
  source, chunk not in evidence, instruction-like text).
* `reports/memory-eval.md` — 25 memory scenarios (stale preference, contradicting
  decision, false inference, deletion request, expired context, cross-workspace,
  injected instruction, unapproved save) against six violation counters that must be 0.

## 7. Development environment and isolation

Each git worktree uses its own database `genesis_wt_<dir>_<hash>`
(`scripts/wt-env.sh`, `scripts/wt-db.sh`). Tests refuse to run in the shared local
database `genesis_engine` unless `CI=true` or `GENESIS_ALLOW_SHARED_DB=1`
(`tests/conftest.py`). See [TESTING.md](TESTING.md).
