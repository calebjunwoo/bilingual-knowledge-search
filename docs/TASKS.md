# Tasks

Pick the highest-priority task whose prerequisites are met. Claim it by working on a
branch named after its id (`feat/T01-memory-cli`). When done, move it to "Done" with the
commit hash and update [STATUS.md](STATUS.md).

Priority: **P0** blocks other work · **P1** next milestone · **P2** later.
Every task also has the general done rules in [AGENTS.md](../AGENTS.md) §6.

## Open

### T01 — Memory CLI (P1, closes the M6 gap)
- **Why:** memory is reachable only from Python; the review step needs a human-usable surface.
- **Prerequisites:** none.
- **Scope:** `python -m genesis memory propose|review|resolve|pending|history|edit|archive|delete|recall`
  as thin wrappers over `genesis/memory.py`. No new state rules.
- **Done when:** every subcommand has a test driving the CLI (`main([...])`) in the worktree DB;
  a forbidden principal gets a non-zero exit and no row change; README shows a propose → review → recall example.
- **Automatable:** yes.

### T02 — Evaluation regression in CI (P1, M7)
- **Why:** reports are committed by hand; a regression could slip in.
- **Prerequisites:** none.
- **Scope:** a CI step that runs the parts that need no model — lexical retrieval eval and
  `memory_eval` — and fails when a metric drops below the committed value
  (exact for memory violations = 0, tolerance 0.01 for lexical metrics).
- **Done when:** CI fails on a deliberately broken branch and passes on `master`; documented in TESTING.md.
- **Status:** implemented and independently reviewed on `feat/T02-eval-regression`. Local PostgreSQL 18 checks passed on `c4bd912`; injected regressions failed with exit 1. Hosted PostgreSQL 17 pass and deliberate failure are pending.
- **Automatable:** yes.

### T03 — Markdown export (P1, M7)
- **Why:** MVP scope; users must be able to take their data out with provenance.
- **Prerequisites:** none (T01 helpful for exporting memory).
- **Scope:** `python -m genesis export --as <h> --workspace <ws> --out <dir>`: one Markdown file per
  live document (current version) with frontmatter (title, source URI, imported/effective dates, version id,
  content hash) and optionally approved memory as a separate file with source links. ACL inside SQL;
  deleted documents excluded; refuse to write inside the repository's `fixtures/`.
- **Done when:** tests cover ACL (viewer allowed, non-member refused), deleted-document exclusion,
  frontmatter round trip (re-import yields `unchanged`), and no secret-flagged content in output.
- **Automatable:** yes.

### T04 — Date-aware answers for temporal questions (P1)
- **Why:** temporal grounded rate 0.3.
- **Prerequisites:** none; re-run `eval` before and after.
- **Scope:** use `document_versions.effective_at` (and frontmatter dates) to prefer the newest
  decision and label older evidence as superseded in `limitations`; no change to ACL or verifier rules.
- **Done when:** temporal grounded on holdout improves and no other category drops more than 0.02;
  reports and STATUS updated.
- **Automatable:** yes.

### T05 — Cross-lingual abstains and citation precision (P1)
- **Why:** false abstain 0.6 on cross-lingual questions; citation precision 0.917 < 0.95.
- **Prerequisites:** T07 recommended first so tuning is not overfit to 25 queries.
- **Scope:** options to compare — cross-lingual similarity calibration in the gate, local query
  translation/expansion (no external API), sentence-level re-scoring. Tune on `tune`, report on `holdout`.
- **Done when:** cross-lingual false abstain and citation precision improve on holdout with abstain accuracy kept at 1.0.
- **Automatable:** yes.

### T06 — Authentication, app role and row-level security (P2)
- **Why:** `--as` is trusted; tests run as a superuser, so RLS would be bypassed.
- **Prerequisites:** decision Q2 (API / UI) for the auth mechanism; the DB part can start earlier.
- **Scope:** non-superuser application role, RLS policies mirroring the `_VISIBLE` ACL, and the
  existing suite running as that role.
- **Done when:** full suite passes as the app role with RLS on; a direct SQL query as the app role cannot read another workspace.
- **Automatable:** mostly; role creation needs a DB superuser once.

### T07 — Evaluation set v2 (P1)
- **Why:** v1 is small and written together with the fixtures.
- **Prerequisites:** none.
- **Scope:** new invented documents (≥ 50) and ≥ 50 queries written without looking at the
  documents; chunk-span labels (stable via character offsets of a content hash, not chunk ids);
  keep v1 for regression; compare vector vs hybrid vs hybrid + local reranker.
- **Done when:** `eval/queries.v2.jsonl` + report committed; v1 numbers unchanged.
- **Automatable:** partly; labels need a human spot check.

### T08 — Observability (P2, M7)
- **Scope:** a `trace_id` shared by `retrieval_runs`, `answer_runs` and memory actions; structured
  JSON logs (ids and timings only); a documented log schema.
- **Done when:** one answer can be traced end to end from its logs; tests assert no text in logs.
- **Automatable:** yes.

### T09 — LLM answer provider (P2, **blocked by Q1**)
- **Scope:** an `AnswerModel` implementation; the verifier stays the gate; budget and kill switch;
  prompt-injection tests re-run.
- **Done when:** decided by Q1; must keep `reports/answer-eval.md` metrics at least at current values.

### T10 — Read-only HTTP API (P2, **blocked by Q2**)
- **Scope:** search, answer, documents, versions, memory read endpoints over the existing functions.
- **Done when:** API tests mirror the CLI tests; no endpoint bypasses the SQL ACL.

## Decisions needed from the maintainer

| id | question | blocks |
|---|---|---|
| Q1 | Answer model: stay extractive, local LLM, or external API (what data may leave, budget)? | T09 |
| Q2 | Interface: CLI only, HTTP API, and/or a web UI; which stack? | T06 (auth part), T10 |
| Q3 | Project naming: GitHub repository name vs package name `genesis` / docs "GENESIS". | docs consistency |
| Q4 | Real-data pilot: which folders, consent scope, retention. | M8 |

## Done

| id | task | commit |
|---|---|---|
| — | M1–M6 engines, CI | see `git log` up to 945975f |
| A01 | Agent docs, per-worktree DB isolation, shared-DB guard | branch `agentops/setup` |
