# PRD — GENESIS bilingual knowledge engine

## Problem

Notes, decisions and reference material in Korean and English end up scattered. AI
assistants that "remember" things rarely show where a fact came from, whether it is still
current, or how to delete it. Personal and work material also get mixed.

## Product

A self-hosted knowledge engine that keeps personal and business notes in separate
workspaces and offers:

1. **Retrieval** across Korean and English (full-text, local-model vector, hybrid).
2. **Grounded answers**: every claim cites an exact span of a source document; when the
   evidence is missing or does not verify, the engine says so instead of answering.
3. **Approved memory**: durable facts (preferences, project decisions, short-term context)
   are proposed, reviewed by a person, versioned, can expire, and can be edited or deleted.
4. **Continuous evaluation**: a fixed, labeled query set and reproducible reports so every
   change to retrieval, answering or memory is measured.

Primary user: one person who manages mixed-language research, planning and marketing
material and wants answers they can check. Secondary: the same person's work and personal
spaces kept apart; later, sharing selected documents with collaborators.

## Principles (non-negotiable)

* Only documents the user explicitly selects are ingested. No crawling, no automatic
  collection of chats, no external accounts.
* No factual statement without a citation; abstain when evidence is insufficient.
* Nothing becomes memory without human approval; conflicts are reviewed, never
  silently overwritten ("latest wins" is not allowed). Sensitive personal facts are not
  stored by default.
* Access control is enforced inside the database query for search, answers and memory.
* Deletion removes the document and everything derived from it (chunks, embeddings,
  snapshots, citations, memory links).
* Text does not leave the machine: the embedding model runs locally; there is no external
  LLM call in the current version.

## Scope

**MVP (P0)** — workspace separation; Markdown/text ingest with dedupe, versions and
deletion; hybrid retrieval; grounded Q&A with abstention; memory lifecycle; fixed
evaluation set and reports; Markdown export with source metadata.

**P1** — PDF and allowed web pages; query rewriting and a reranker for KR/EN; date-aware
answers; a memory review interface; a read-only HTTP API and tools for agents.

**Out of scope for now** — autonomous agents that write to external services, voice or
video capture, browser-history collection, unreviewed memory, graph databases as a
prerequisite.

## Success metrics (targets, measured on the holdout split)

| metric | target | current (see STATUS.md) |
|---|---|---|
| Retrieval Recall@5 | ≥ 0.85 | 0.943 (vector, hybrid) |
| Citation precision | ≥ 0.95 | 0.917 |
| Unsupported factual claims | ≤ 5 % | not measured directly |
| Cross-workspace leaks | 0 | 0 |
| Deleted content retrievable | 0 | 0 in tests |
| Search latency p95 (50 queries, local) | ≤ 3 s | < 0.1 s |
| Memory evaluation violations | 0 | 0 of 25 scenarios |

The evaluation set is small and written by the same author as the fixtures; numbers are
a regression floor, not a quality claim (see TASKS.md for a harder set).
