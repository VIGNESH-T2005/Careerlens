"""Tests for src/evaluation.py (Phase 4)."""

import json

import numpy as np
import pytest

from src import config
from src.data_loader import load_jobs
from src.evaluation import (
    EvalCase,
    EvaluationError,
    evaluate_case,
    load_eval_cases,
    precision_at_k,
    run_evaluation,
)


# --- the metric -----------------------------------------------------------------------

def test_precision_at_k_perfect_partial_and_zero():
    relevant = {"A", "B", "C"}
    assert precision_at_k(["A", "B", "C", "X", "Y"], relevant, k=5) == pytest.approx(0.6)
    assert precision_at_k(["A", "B", "C", "A", "B"], relevant, k=5) == 1.0
    assert precision_at_k(["X", "Y", "Z", "W", "V"], relevant, k=5) == 0.0


def test_precision_only_looks_at_the_top_k():
    # The relevant job sits at position 6, outside the top 5.
    assert precision_at_k(["X", "X", "X", "X", "X", "A"], {"A"}, k=5) == 0.0


def test_precision_divides_by_k_when_fewer_results_exist():
    assert precision_at_k(["A", "B"], {"A", "B"}, k=5) == pytest.approx(0.4)


def test_precision_rejects_bad_k():
    with pytest.raises(ValueError):
        precision_at_k(["A"], {"A"}, k=0)


# --- loading cases ----------------------------------------------------------------------

def write_cases(tmp_path, cases):
    path = tmp_path / "eval.json"
    path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
    return path


GOOD_CASE = {"id": "c1", "query": "python jobs", "relevant_job_ids": ["DEMO-001", "DEMO-002"]}


def test_real_eval_file_is_valid_and_matches_the_dataset():
    jobs, _ = load_jobs()
    cases = load_eval_cases(valid_job_ids=set(jobs["job_id"]))
    assert len(cases) >= 5
    assert len({c.case_id for c in cases}) == len(cases)
    # Each query needs at least 5 relevant jobs, or Precision@5 could never reach 1.0.
    assert all(len(c.relevant_job_ids) >= config.EVAL_K for c in cases)


def test_valid_case_loads_with_defaults(tmp_path):
    case = load_eval_cases(write_cases(tmp_path, [GOOD_CASE]))[0]
    assert case.experience_level == "Fresher" and case.work_preference == "Any" and case.skills == ()


def test_missing_file_and_bad_json(tmp_path):
    with pytest.raises(EvaluationError, match="not found"):
        load_eval_cases(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(EvaluationError, match="not valid"):
        load_eval_cases(bad)


def test_invalid_cases_are_rejected(tmp_path):
    with pytest.raises(EvaluationError, match="no cases"):
        load_eval_cases(write_cases(tmp_path, []))
    with pytest.raises(EvaluationError, match="missing"):
        load_eval_cases(write_cases(tmp_path, [{"id": "x", "query": "q"}]))
    with pytest.raises(EvaluationError, match="empty"):
        load_eval_cases(write_cases(tmp_path, [{**GOOD_CASE, "relevant_job_ids": []}]))
    with pytest.raises(EvaluationError, match="Duplicate"):
        load_eval_cases(write_cases(tmp_path, [GOOD_CASE, GOOD_CASE]))
    with pytest.raises(EvaluationError, match="invalid experience"):
        load_eval_cases(write_cases(tmp_path, [{**GOOD_CASE, "experience_level": "10 years"}]))


def test_unknown_job_ids_are_reported(tmp_path):
    path = write_cases(tmp_path, [{**GOOD_CASE, "relevant_job_ids": ["DEMO-001", "NOPE-999"]}])
    with pytest.raises(EvaluationError, match="NOPE-999"):
        load_eval_cases(path, valid_job_ids={"DEMO-001"})


# --- running the evaluation (with a controllable stand-in model) ---------------------------------

class OracleModel:
    """Maps every text to the same vector, so only the job embeddings decide the ranking."""

    def encode(self, texts, **kwargs):
        return np.tile(np.array([1.0, 0.0], dtype=np.float32), (len(texts), 1))


def embeddings_for(jobs, relevant_ids, relevant_first=True):
    """Relevant jobs point the same way as the query (or the opposite way)."""
    hit, miss = (np.array([1.0, 0.0]), np.array([0.0, 1.0]))
    if not relevant_first:
        hit, miss = miss, hit
    return np.array([hit if j in relevant_ids else miss for j in jobs["job_id"]], dtype=np.float32)


@pytest.fixture(scope="module")
def jobs():
    return load_jobs()[0]


def test_perfect_ranking_scores_1_and_worst_scores_0(jobs):
    relevant = {f"DEMO-{i:03d}" for i in range(31, 41)}  # 10 relevant jobs
    case = EvalCase("c", "any query", tuple(relevant))
    semantic_only = config.SEMANTIC_ONLY_WEIGHTS

    good = evaluate_case(case, jobs, embeddings_for(jobs, relevant), OracleModel(), weights=semantic_only)
    assert good["precision"] == 1.0 and good["hits"] == 5

    bad = evaluate_case(case, jobs, embeddings_for(jobs, relevant, relevant_first=False), OracleModel(), weights=semantic_only)
    assert bad["precision"] == 0.0 and "*" not in bad["top_results"]


def test_top_results_marks_relevant_jobs(jobs):
    relevant = {"DEMO-031"}
    case = EvalCase("c", "any query", tuple(relevant))
    row = evaluate_case(case, jobs, embeddings_for(jobs, relevant), OracleModel(), weights=config.SEMANTIC_ONLY_WEIGHTS)
    assert row["top_results"].startswith("DEMO-031*")
    assert row["precision"] == pytest.approx(0.2)


def test_run_evaluation_averages_precision(jobs):
    cases = [
        EvalCase("all-hit", "q", tuple(f"DEMO-{i:03d}" for i in range(31, 41))),
        EvalCase("one-hit", "q", ("DEMO-031",)),
    ]
    embeddings = embeddings_for(jobs, {f"DEMO-{i:03d}" for i in range(31, 41)})
    result = run_evaluation(cases, jobs, embeddings, OracleModel(), weights=config.SEMANTIC_ONLY_WEIGHTS)
    assert list(result.per_query["precision"]) == [1.0, pytest.approx(0.2)]
    assert result.mean_precision == pytest.approx(0.6)
    assert result.k == 5


def test_run_evaluation_rejects_empty_case_list(jobs):
    with pytest.raises(EvaluationError):
        run_evaluation([], jobs, np.zeros((len(jobs), 2)), OracleModel())
