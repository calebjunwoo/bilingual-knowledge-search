# Testing

## Quick reference

```bash
source scripts/wt-env.sh            # this worktree's DB, model cache, python
scripts/wt-db.sh verify             # migrations up/down/up + full pytest (the done check)
scripts/wt-db.sh test -k memory -q  # any pytest arguments
scripts/wt-db.sh test -m "not model"   # what CI runs (no model needed)
"$GENESIS_PYTHON" -m genesis eval   # rebuild genesis_eval in this DB and rewrite reports/
scripts/wt-db.sh status             # DB name, schemas, applied migrations
scripts/wt-db.sh drop               # remove this worktree's DB
```

## Database isolation

| where | database | schemas |
|---|---|---|
| each git worktree (local) | `genesis_wt_<dir>_<6-char hash of the path>` | `genesis` (CLI), `genesis_test`, `genesis_test_migrations`, `genesis_eval`, `genesis_eval_gate_<run-id>`, `genesis_verify` (temporary) |
| CI | throwaway `genesis_ci` in a `pgvector/pgvector:pg17` service container | same names |
| shared local database `genesis_engine` | never used by tests | — |

* `scripts/wt-env.sh` derives the database name from the worktree path, so two worktrees
  never share a database and the same worktree always gets the same one.
* `scripts/wt-db.sh` only creates or drops databases named `genesis_wt_*`.
* `tests/conftest.py` stops the run with a usage error if the target database is
  `genesis_engine`, unless `CI=true` (GitHub Actions) or `GENESIS_ALLOW_SHARED_DB=1`.
  The destructive CLI commands `eval` and `migrate --down` refuse it the same way
  (`genesis.db.targets_shared_db`, tested in `tests/test_guards.py`).
  `eval-gate` requires an explicit database name distinct from `genesis_engine` even
  when either override is set.
* Inside one database, tests drop and rebuild `genesis_test` and `genesis_test_migrations`
  (`GENESIS_TEST_SCHEMA` renames both), and `eval` drops and rebuilds `genesis_eval`.
  So: one test run and one eval at a time **per worktree**; any number of worktrees in parallel.

## Test suites

| file | covers |
|---|---|
| `tests/test_acl.py` | roles, cross-workspace refusal (also when the Python pre-check is bypassed), revoked membership, viewer cannot write |
| `tests/test_import.py` | dedupe (3 imports, CRLF/BOM copies, whole corpus), new versions, citation offsets, secret and file-type rejection |
| `tests/test_textproc.py` | normalization (line endings, BOM, NFC/NFD Hangul), frontmatter, chunk slices, Hangul particles, secret detection |
| `tests/test_deletion.py` | immediate disappearance, job purge, idempotent request, re-import after deletion |
| `tests/test_vector.py` | vector / hybrid ACL, deletion of embeddings, RRF, snapshots; 1 real-model test |
| `tests/test_answer.py` | 4 abstain reasons, verifier checks, injection handling, logs without text; 1 real-model test |
| `tests/test_memory.py` | 25 memory scenarios + "0 violations" |
| `tests/test_migrations_and_eval.py` | migration round trip, lexical eval floor, log hashing |
| `tests/test_eval_gate.py` | lexical tolerance, coverage, leakage, memory failures, malformed baseline, CLI status and database guard |

Real-model tests (`@pytest.mark.model`) need the downloaded model
(`python -m genesis download-model`, ≈1.1 GB, one time) and are skipped when it is missing.
CI deselects them.

## Migrations

* Plain SQL in `migrations/NNNN_name.up.sql` / `.down.sql`, applied in order and recorded in
  `<schema>.schema_migrations`. `migrate --down` rolls back **every** applied migration.
* A new migration needs: a `down` that removes everything the `up` created, the expected list
  in `tests/test_migrations_and_eval.py`, new tables added to `TABLES` in `tests/conftest.py`,
  and `scripts/wt-db.sh verify` passing.

## Evaluation

* `eval/queries.v1.jsonl`: 50 labeled queries, fixed `split` (25 tune / 25 holdout).
* Tune only on `tune`; report `holdout`. Commit `reports/` only when metrics change and say why.
* Latency numbers vary run to run; they are not a regression signal at this corpus size.

### Model-free regression gate

With the worktree test database provisioned and pgvector enabled, run:

```bash
source scripts/wt-env.sh
"$GENESIS_PYTHON" -m genesis eval-gate
```

The gate creates a unique schema in that database for each run and drops it when
finished. Concurrent runs use separate schemas. It reads `reports/retrieval-comparison.json` and checks Recall@5, MRR@10,
NDCG@10 and abstain accuracy on both `tune` and `holdout`. The split query counts
must match the baseline and each score must be at least its baseline minus 0.01.
Retrieval must have zero cross-workspace leaks. All registered memory scenarios
must run and pass (currently 25), and all six violation counters must be zero.
The gate uses local fixtures and PostgreSQL and leaves the committed reports untouched.
The existing lexical search can reorder tied chunks because it uses generated IDs.
Ten local gate runs passed against the current fixtures.

The command exits with status 1 for regressions and status 2 for invalid inputs or database errors.
To reproduce a score failure, copy the baseline JSON, set
`strategies.lexical.by_split.tune.recall_at_5` to `1.0`, and run the same command
with `--baseline <path-to-copy>`.

## CI

`.github/workflows/ci.yml`: PostgreSQL 17 + pgvector service, Python 3.13, installs only
`psycopg` and `pytest`, creates the `vector` extension, runs `migrate`, `migrate --down`,
`migrate`, `pytest -v -m "not model"`, then `python -m genesis eval-gate`.
Hosted T02 verification used two draft pull requests without merging either branch.
The [normal candidate](https://github.com/calebjunwoo/bilingual-knowledge-search/actions/runs/48947746660)
at `9d54e34` passed tests and the gate on PostgreSQL 17. The
[negative candidate](https://github.com/calebjunwoo/bilingual-knowledge-search/actions/runs/48947738845)
at `33d1c52` passed the same 122 tests and changed only the synthetic holdout
query `t04`. Its gate returned 1 because holdout Recall@5 fell to 0.7159,
below the 0.7514 minimum. Both runs deselected the two real-model tests.
