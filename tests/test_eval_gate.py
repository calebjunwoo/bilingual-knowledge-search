"""Model-free regressions for the gate's policy and CLI status codes."""
import json
from unittest.mock import MagicMock, Mock

import psycopg
import pytest

from genesis import db, eval_gate, memory_eval
from genesis.__main__ import main


@pytest.fixture
def lexical():
    return json.loads(eval_gate.BASELINE.read_text(encoding="utf-8"))["strategies"]["lexical"]


@pytest.fixture
def baseline():
    return eval_gate.load_baseline(eval_gate.BASELINE)


@pytest.fixture
def memory():
    cases = [{"id": case.id, "passed": True} for case in memory_eval.SCENARIOS]
    return {"cases": cases, "passed": len(cases), "n": len(cases),
            "violations": dict.fromkeys(memory_eval.METRICS, 0)}


@pytest.mark.parametrize("split", eval_gate.SPLITS)
@pytest.mark.parametrize("metric", eval_gate.METRICS)
def test_lexical_gate_includes_tolerance_boundary(lexical, baseline, split, metric):
    scores = lexical["by_split"][split]
    scores[metric] = round(scores[metric] - 0.01, 4)
    assert eval_gate.retrieval_failures(lexical, baseline) == []
    scores[metric] -= 0.0001
    [failure] = eval_gate.retrieval_failures(lexical, baseline)
    assert f"{split}.{metric}" in failure


def test_lexical_gate_requires_coverage_and_zero_leakage(lexical, baseline):
    lexical["cross_workspace_leaks"] = 1
    lexical["by_split"]["tune"]["n"] -= 1
    lexical["overall"]["n"] -= 1
    leakage, coverage = eval_gate.retrieval_failures(lexical, baseline)
    assert "cross_workspace_leaks = 1" in leakage
    assert "tune.n = 24, expected 25" in coverage


@pytest.mark.parametrize("bad_score", [None, "0.9", True, float("nan"), 1.1])
def test_malformed_baseline_metrics_fail(tmp_path, bad_score):
    report = json.loads(eval_gate.BASELINE.read_text(encoding="utf-8"))
    report["strategies"]["lexical"]["by_split"]["tune"]["mrr_at_10"] = bad_score
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match=r"invalid retrieval baseline.*tune\.mrr_at_10"):
        eval_gate.load_baseline(path)


@pytest.mark.parametrize("content", [None, "{", "{}"])
def test_invalid_baseline_fails_before_db_connection(monkeypatch, tmp_path, capsys, content):
    monkeypatch.setenv("GENESIS_DATABASE_URL", "dbname=genesis_wt_dry_run")
    monkeypatch.setattr(db, "connect", lambda *args: pytest.fail("unexpected database connection"))
    path = tmp_path / "baseline.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert main(["eval-gate", "--baseline", str(path)]) == 2
    assert "invalid retrieval baseline" in capsys.readouterr().err


@pytest.mark.parametrize("url", [None, "dbname=genesis_engine", "host=localhost"])
def test_eval_gate_refuses_shared_or_unspecified_db(monkeypatch, capsys, url):
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GENESIS_ALLOW_SHARED_DB", "1")
    if url is None:
        monkeypatch.delenv("GENESIS_DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("GENESIS_DATABASE_URL", url)
    monkeypatch.setattr(db, "connect", lambda *args: pytest.fail("unexpected database connection"))
    assert main(["eval-gate"]) == 2
    assert "refusing" in capsys.readouterr().err


@pytest.mark.parametrize(("failures", "code"), [([], 0), (["example regression"], 1)])
def test_eval_gate_returns_result_status(monkeypatch, capsys, failures, code):
    monkeypatch.setenv("GENESIS_DATABASE_URL", "dbname=genesis_wt_dry_run")
    monkeypatch.setattr(eval_gate, "run", lambda path: failures)
    assert main(["eval-gate"]) == code
    captured = capsys.readouterr()
    if failures:
        assert "example regression" in captured.err
    else:
        assert "evaluation gate passed" in captured.out


def test_eval_gate_reports_database_error_separately(monkeypatch, capsys):
    monkeypatch.setenv("GENESIS_DATABASE_URL", "dbname=genesis_wt_dry_run")
    monkeypatch.setattr(eval_gate, "run", Mock(side_effect=psycopg.OperationalError("private diagnostic")))

    assert main(["eval-gate"]) == 2
    captured = capsys.readouterr()
    assert captured.err == "evaluation gate could not run: database error (OperationalError)\n"


def test_memory_gate_requires_success_and_zero_violations(memory):
    assert eval_gate.memory_failures(memory) == []
    case = memory["cases"][0]
    case["passed"] = False
    memory["passed"] -= 1
    memory["violations"]["wrong_saved"] = 1
    failures = eval_gate.memory_failures(memory)
    assert any(f"failed memory scenarios: {case['id']}" in f for f in failures)
    assert any("wrong_saved = 1" in f for f in failures)


def test_memory_gate_rejects_missing_case_and_counter_despite_matching_totals(memory):
    missing = memory["cases"].pop()["id"]
    memory["passed"] -= 1
    memory["n"] -= 1
    del memory["violations"]["wrong_saved"]
    coverage, counters = eval_gate.memory_failures(memory)
    assert missing in coverage
    assert "violation counters" in counters


def test_gate_runs_only_lexical_and_memory_in_its_own_schema(monkeypatch, lexical, memory):
    monkeypatch.setenv("GENESIS_DATABASE_URL", "dbname=genesis_wt_dry_run")
    evaluate_conn = MagicMock()
    evaluate_conn.__enter__.return_value = evaluate_conn
    connect = Mock(return_value=evaluate_conn)
    migrate = Mock()
    seed = Mock()
    retrieval = Mock(return_value=lexical)
    scenarios = Mock(return_value=memory)
    monkeypatch.setattr(db, "connect", connect)
    monkeypatch.setattr(db, "migrate", migrate)
    monkeypatch.setattr(eval_gate.demo, "seed", seed)
    monkeypatch.setattr(eval_gate.evaluate, "run", retrieval)
    monkeypatch.setattr(memory_eval, "run", scenarios)

    assert eval_gate.run(eval_gate.BASELINE) == []
    (schema,) = connect.call_args.args
    assert schema.startswith(eval_gate.SCHEMA_PREFIX)
    connect.assert_called_once_with(schema, fresh_schema=True)
    assert evaluate_conn.execute.call_args.args[0].as_string() == f'DROP SCHEMA "{schema}" CASCADE'
    evaluate_conn.rollback.assert_called_once()
    evaluate_conn.commit.assert_called_once()
    migrate.assert_called_once_with(evaluate_conn)
    seed.assert_called_once_with(evaluate_conn)
    retrieval.assert_called_once_with(evaluate_conn, record=False)
    scenarios.assert_called_once_with(evaluate_conn, raise_operational_errors=True)


def test_cleanup_failure_preserves_the_evaluation_error(monkeypatch, capsys):
    monkeypatch.setenv("GENESIS_DATABASE_URL", "dbname=genesis_wt_dry_run")
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.rollback.side_effect = psycopg.OperationalError("connection closed")
    error = ValueError("evaluation failed")
    monkeypatch.setattr(db, "connect", Mock(return_value=conn))
    monkeypatch.setattr(db, "migrate", Mock(side_effect=error))

    with pytest.raises(ValueError, match="evaluation failed") as raised:
        eval_gate.run(eval_gate.BASELINE)

    assert raised.value is error
    assert "Could not remove scratch schema" in raised.value.__notes__[0]
    assert main(["eval-gate"]) == 2
    stderr = capsys.readouterr().err
    assert "evaluation gate could not run: evaluation failed" in stderr
    assert "Could not remove scratch schema genesis_eval_gate_" in stderr


def test_memory_gate_propagates_operational_errors_but_reports_still_record_them(monkeypatch):
    scenario = memory_eval.Scenario("unit", "operational", "wrong_saved", "unit test",
                                    Mock(side_effect=psycopg.errors.QueryCanceled("synthetic interruption")))
    monkeypatch.setattr(memory_eval, "SCENARIOS", [scenario])
    monkeypatch.setattr(db, "truncate_all", Mock())
    monkeypatch.setattr(memory_eval, "Ctx", Mock())
    conn = MagicMock()

    assert memory_eval.run(conn)["violations"]["wrong_saved"] == 1
    with pytest.raises(psycopg.errors.QueryCanceled):
        memory_eval.run(conn, raise_operational_errors=True)


def test_gate_reports_operational_deletion_failure(conn, monkeypatch, capsys):
    execute = psycopg.Connection.execute

    def cancel_purge(connection, query, *args, **kwargs):
        if isinstance(query, str) and query.startswith("DELETE FROM chunk_embeddings WHERE chunk_id IN"):
            raise psycopg.errors.QueryCanceled("synthetic interruption during purge")
        return execute(connection, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", cancel_purge)
    assert main(["eval-gate"]) == 2
    diagnostic = capsys.readouterr().err
    assert diagnostic == "evaluation gate could not run: database error (QueryCanceled)\n"
    schema = "genesis_eval_gate_%"
    assert not conn.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE %s", (schema,)).fetchall()


def test_cleanup_only_failure_names_scratch_schema(monkeypatch, capsys, lexical, memory):
    monkeypatch.setenv("GENESIS_DATABASE_URL", "dbname=genesis_wt_dry_run")
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.execute.side_effect = psycopg.OperationalError("private connection details")
    monkeypatch.setattr(db, "connect", Mock(return_value=conn))
    monkeypatch.setattr(db, "migrate", Mock())
    monkeypatch.setattr(eval_gate.demo, "seed", Mock())
    monkeypatch.setattr(eval_gate.evaluate, "run", Mock(return_value=lexical))
    monkeypatch.setattr(memory_eval, "run", Mock(return_value=memory))

    assert main(["eval-gate"]) == 2
    diagnostic = capsys.readouterr().err
    assert "database error (OperationalError)" in diagnostic
    assert "Could not remove scratch schema genesis_eval_gate_" in diagnostic
    assert "private connection details" not in diagnostic
