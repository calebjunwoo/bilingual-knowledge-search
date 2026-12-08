# Roadmap

Milestones M1–M8. Status is backed by
[STATUS.md](STATUS.md); the concrete next tasks are in [TASKS.md](TASKS.md).

| # | milestone | deliverable | exit criterion | status |
|---|---|---|---|---|
| M1 | Repository, fixtures, workspace ACL | repo skeleton, 25 invented fixtures, threat model | personal/business isolation verified by tests | done |
| M2 | Ingest, dedupe, versions, deletion | importer, migrations, import logs | same file imported 3× → no duplicates; deletion verified | done |
| M3 | Lexical and vector baselines | FTS search, embedding index | baseline report on 50 queries | done |
| M4 | Hybrid RRF, citation offsets | retriever, retrieval snapshots | Recall@5 comparison, reproducible runs | done |
| M5 | Grounded answers and abstention | answer service, citation verifier | no free-form answer on no-evidence cases | done (extractive answerer; no LLM provider) |
| M6 | Approval-based memory | lifecycle, versioning, conflict review | edit / conflict / delete regression tests pass | library done; **review interface missing** |
| M6.5 | AgentOps | agent docs, per-worktree DB isolation, CI | agents can work in parallel without DB collisions | done (this change) |
| M7 | Evals, observability, Markdown export | eval regression in CI, trace ids, export bundle | document, memory and citation permissions verified in export | not started |
| M8 | Local pilot and documentation | runbooks, benchmarks, demo | one week of real use logged, targets reviewed, gaps in backlog | not started; needs a decision on real data (TASKS.md Q4) |

## Ordering logic

1. Close the M6 gap with a thin CLI over the existing memory API before any UI.
2. M7 in this order: eval regression in CI → Markdown export → observability.
3. Quality work that moves the PRD metrics (temporal answers, cross-lingual abstains,
   citation precision) runs alongside M7 but must come with a harder evaluation set.
4. HTTP API, UI and an LLM provider wait for maintainer decisions (TASKS.md "Decisions").
