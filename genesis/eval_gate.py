"""Model-free CI gate for the committed lexical and memory evaluation suites."""
from collections import Counter
from decimal import Decimal
import json
from uuid import uuid4
from pathlib import Path

from psycopg import Error as DatabaseError
from psycopg import sql

from . import db, demo, evaluate, memory_eval

BASELINE = Path(__file__).resolve().parent.parent / "reports" / "retrieval-comparison.json"
SCHEMA_PREFIX = "genesis_eval_gate_"
SPLITS = ("tune", "holdout")
METRICS = ("recall_at_5", "mrr_at_10", "ndcg_at_10", "abstain_accuracy")
TOLERANCE = Decimal("0.01")
MIN_MEMORY_CASES = 25


def _lexical_metrics(report, label):
    """Read and validate only the fields used by the gate."""
    try:
        leaks = report["cross_workspace_leaks"]
        counts = {split: report["by_split"][split]["n"] for split in SPLITS}
        total = report["overall"]["n"]
        scores = {
            split: {metric: report["by_split"][split][metric] for metric in METRICS}
            for split in SPLITS
        }
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{label} is missing or has invalid field {exc}") from exc

    if type(leaks) is not int or leaks < 0:
        raise ValueError(f"{label} cross_workspace_leaks must be a nonnegative integer")
    for split, count in counts.items():
        if type(count) is not int or count <= 0:
            raise ValueError(f"{label} {split}.n must be a positive integer")
    if type(total) is not int or total != sum(counts.values()):
        raise ValueError(f"{label} overall.n must equal the tune and holdout query counts")
    for split, metrics in scores.items():
        for metric, value in metrics.items():
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError(f"{label} {split}.{metric} must be a number in [0, 1]")
    return counts, scores, leaks


def load_baseline(path: Path):
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["dataset"] != evaluate.DEFAULT_DATASET.name:
            raise ValueError(f"dataset must be {evaluate.DEFAULT_DATASET.name}")
        counts, scores, leaks = _lexical_metrics(report["strategies"]["lexical"], "lexical baseline")
        if leaks:
            raise ValueError("lexical baseline must have zero cross_workspace_leaks")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"invalid retrieval baseline {path}: {exc}") from exc
    return counts, scores


def retrieval_failures(report, baseline):
    expected_counts, expected_scores = baseline
    counts, scores, leaks = _lexical_metrics(report, "lexical result")
    failures = []
    if leaks:
        failures.append(f"lexical cross_workspace_leaks = {leaks}, expected zero")
    for split in SPLITS:
        if counts[split] != expected_counts[split]:
            failures.append(f"lexical {split}.n = {counts[split]}, expected {expected_counts[split]}")
        for metric in METRICS:
            score = scores[split][metric]
            minimum = Decimal(str(expected_scores[split][metric])) - TOLERANCE
            if Decimal(str(score)) < minimum:
                failures.append(f"lexical {split}.{metric} = {score}, minimum {minimum}")
    return failures


def memory_failures(report):
    expected = Counter(s.id for s in memory_eval.SCENARIOS)
    try:
        cases = report["cases"]
        counts = Counter(case["id"] for case in cases)
        passed = report["passed"]
        total = report["n"]
        violations = report["violations"]
        failed = [case["id"] for case in cases if case["passed"] is not True]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"invalid memory result: {exc}") from exc

    failures = []
    if (len(expected) < MIN_MEMORY_CASES or any(n != 1 for n in expected.values())
            or counts != expected):
        failures.append(f"memory scenario coverage mismatch: expected at least {MIN_MEMORY_CASES} "
                        f"unique cases from the registry, missing {sorted(expected - counts)}, "
                        f"unexpected or repeated {sorted(counts - expected)}")
    if type(total) is not int or total != len(cases) or type(passed) is not int or passed != total:
        failures.append(f"memory scenarios passed {passed}/{total}, expected all {len(cases)} to pass")
    if failed:
        failures.append(f"failed memory scenarios: {', '.join(failed)}")
    if not isinstance(violations, dict) or set(violations) != set(memory_eval.METRICS):
        failures.append("memory result must contain all violation counters")
    else:
        for metric, count in violations.items():
            if type(count) is not int or count != 0:
                failures.append(f"memory {metric} = {count}, expected integer zero")
    return failures


def _drop_schema(conn, schema):
    try:
        conn.rollback()
        conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        conn.commit()
    except DatabaseError as exc:
        exc.add_note(f"Could not remove scratch schema {schema}: {type(exc).__name__}")
        raise


def run(path: Path) -> list[str]:
    if db.targets_shared_db(allow_override=False):
        raise ValueError(f"refusing to run 'eval-gate' without an explicit test database distinct "
                         f"from '{db.SHARED_DB}': run `source scripts/wt-env.sh` first")
    baseline = load_baseline(path)
    schema = SCHEMA_PREFIX + uuid4().hex
    with db.connect(schema, fresh_schema=True) as conn:
        try:
            db.migrate(conn)
            demo.seed(conn)
            retrieval = evaluate.run(conn, record=False)
            memory = memory_eval.run(conn, raise_operational_errors=True)
        except BaseException as evaluation_error:
            try:
                _drop_schema(conn, schema)
            except DatabaseError as cleanup_error:
                evaluation_error.add_note(cleanup_error.__notes__[-1])
            raise
        else:
            _drop_schema(conn, schema)
    return retrieval_failures(retrieval, baseline) + memory_failures(memory)
