# Bilingual knowledge search

Search, grounded answers and approved memory over Korean and English notes, built on PostgreSQL and pgvector. A local embedding model does the vector work, so no text leaves the machine.

The sample corpus is 25 invented Markdown notes: the marketing files of a fictional tea subscription company (brand voice, a pricing test, a Q3 plan, customer interview notes, a postmortem) and a set of personal notes. Personal and business notes sit in separate workspaces, and every query is filtered by who is asking.

## What it does

- Imports Markdown and text files as versioned documents. The same file imported three times is one document with one version (sha256 dedupe). A file that looks like it holds a secret is refused.
- Splits documents into chunks with exact character offsets, so every citation points to a span.
- Retrieves three ways: PostgreSQL full-text search with Korean bigrams, pgvector cosine over `intfloat/multilingual-e5-base`, and a hybrid of the two with reciprocal rank fusion (k = 60).
- Answers with citations. An extractive answerer cites each claim, a verifier checks the citation against the chunk, and a gate decides when to abstain.
- Keeps memory only with approval: a fact is proposed, reviewed by a person and then committed, and it can expire, be edited or be deleted.
- Deletes in two phases, removing embeddings, retrieval snapshots and answer citations along with the document.
- Logs searches and answers as ids, ranks and scores, never as text.

## Run it

Requirements: Python 3.11+, PostgreSQL 16 with the pgvector extension. Copy `.env.example` to `.env`, create the database and the restricted app role, then:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m genesis.cli migrate
.venv/bin/python -m genesis.cli import --workspace business fixtures/business/*.md
.venv/bin/python -m genesis.cli search --workspace business --query "프라이싱 테스트 결과"
.venv/bin/python -m genesis.cli ask --workspace business --query "What was the pricing test result?"
.venv/bin/python -m genesis.cli serve
```

The API is at `http://127.0.0.1:8000`; health is at `GET /health`.

## Design choices

- **Python 3.15.2 (system Homebrew), project venv only.** Every needed library installs from binary wheels on 3.15: torch 2.15.0 (cp315), sentence-transformers 6.3.0, transformers 5.24.0, tokenizers and psycopg. So `requires-python` is `>=3.11` and the code avoids anything version-specific. CI runs 3.12, 3.13 and 3.14.
- **`intfloat/multilingual-e5-base` for embeddings.** A Korean and English model that runs locally and is small enough for a laptop. On the held-out queries it matches the larger `bge-m3` (0.943 Recall@5 either way) and is much smaller to download. The full comparison is in [reports/retrieval-comparison.md](reports/retrieval-comparison.md).
- **Three retrieval strategies behind one interface**, so full-text, vector and hybrid can be compared on the same queries rather than argued about.
- **Answers are extractive and cited**, with a verifier and an abstain gate, so a claim can always be traced to a span in a document.
- **Memory is approval-based**: nothing is remembered until a person commits it.

## Verification

Retrieval and answer numbers come from the holdout half of 50 labeled queries, which was not used for tuning.

| | Result |
|---|---|
| Retrieval | Recall@5 0.761 with full-text search, 0.943 with vector or hybrid |
| Korean to English and back | Cross-lingual Recall@5 over all 10 cross-lingual queries: 0.0 with full-text search, 0.8 with vector or hybrid |
| Answers | The abstain gate lifts abstain accuracy from 0.333 to 1.000 and citation precision from 0.727 to 0.917; false abstains rise from 0 to 0.182 |
| Memory | 25 of 25 scenarios pass, with zero wrong saves, stale reuse, leftovers after deletion or cross-workspace leaks |
| Isolation | 0 results leaked across workspaces in any strategy |

Detailed retrieval results (holdout, n=24):

| Strategy | Recall@5 | Recall@10 | MRR |
|---|---|---|---|
| full-text | 0.761 | 0.796 | 0.708 |
| vector | 0.943 | 0.970 | 0.898 |
| hybrid | 0.943 | 0.970 | 0.910 |

What the numbers show:

- Vector and hybrid retrieval tie on recall; hybrid ranks slightly better (MRR 0.910 vs 0.898). Full-text search cannot cross languages at all: cross-lingual Recall@5 is 0.0, against 0.8 for vector or hybrid.
- The abstain gate is worth its false abstains: abstain accuracy goes from 0.333 to 1.000 and citation precision from 0.727 to 0.917, at the cost of refusing 18.2% of answerable questions.

Full reports: [retrieval](reports/retrieval-comparison.md), [answers](reports/answer-eval.md), [memory](reports/memory-eval.md). Architecture, data model and threat model: [architecture.md](architecture.md).

```bash
.venv/bin/python -m pytest
.venv/bin/python eval/run_retrieval.py --split holdout
.venv/bin/python eval/run_answers.py --split holdout
.venv/bin/python eval/run_memory.py
```

Tests need a PostgreSQL 16 database with pgvector; `tests/conftest.py` documents the setup. The eval scripts need the embedding model, about 1.1 GB, downloaded on first run.

## Scope

The corpus is invented and the evaluation set is small (50 labeled queries, 25 memory scenarios), so the numbers compare strategies on this corpus rather than estimate quality at scale. The answerer is extractive, not generative. There is no authentication yet — the actor is a header — so this is a single-machine tool, not a multi-user service. The secret check on import is a few regular expressions, not a scanner. OCR, PDFs, file watching and a chat UI are out of scope.

## Layout

- `genesis/` — the package: import, chunking, embeddings, retrieval, answers, memory, API and CLI
- `migrations/` — schema, applied in order
- `fixtures/` — the sample corpus and memory scenarios
- `eval/` — the evaluation runners and the labeled queries
- `reports/` — generated results
- `tests/` — test suite

## Licence

MIT. See [LICENSE](LICENSE).
