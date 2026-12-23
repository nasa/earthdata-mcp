"""Pytest entry point for the Langfuse MCP regression experiment."""

import os
import pytest
from types import SimpleNamespace

from evals import regression_test
from evals.regression_test import (
    EXPECTED_SCORE_APPLIES,
    NON_GATING_EVALUATORS,
    _summarize_experiment,
    run_all_experiments,
    run_experiment,
)


# ---------------------------------------------------------------------------
# Unit tests of the regression testing harness
# ---------------------------------------------------------------------------
def _item_result(item_id, evaluations, metadata=None):
    return SimpleNamespace(
        item=SimpleNamespace(id=item_id, metadata=metadata or {}),
        evaluations=evaluations,
    )


def test_summarize_experiment_fails_when_submitted_item_is_missing_from_results():
    """Langfuse omits items whose task raised; surviving passing scores must not mask that."""
    passing = SimpleNamespace(name="mcp_eval_tool_coverage", value=1.0, comment="ok")
    result = SimpleNamespace(item_results=[_item_result("item-1", [passing])])

    passed, failures = _summarize_experiment(result, {"item-1", "item-2"})

    assert passed is False
    assert [f["item_id"] for f in failures] == ["item-2"]
    assert failures[0]["task_did_not_complete"] is True


def _evaluation(name, value, comment=""):
    return SimpleNamespace(name=name, value=value, comment=comment)


def test_summarize_experiment_passes_when_all_evaluators_score_one():
    result = SimpleNamespace(
        item_results=[
            _item_result(
                "item-1",
                [_evaluation("mcp_eval_tool_coverage", 1.0), _evaluation("other", 1.0)],
            ),
            _item_result("item-2", [_evaluation("mcp_eval_tool_coverage", 1.0)]),
        ]
    )

    passed, failures = _summarize_experiment(result, {"item-1", "item-2"})

    assert passed is True
    assert failures == []


def test_summarize_experiment_fails_on_gating_evaluator_below_one():
    result = SimpleNamespace(
        item_results=[
            _item_result(
                "item-1",
                [
                    _evaluation("mcp_eval_tool_coverage", 1.0),
                    _evaluation("mcp_eval_argument_quality", 0.0, "wrong args"),
                ],
            )
        ]
    )

    passed, failures = _summarize_experiment(result, {"item-1"})

    assert passed is False
    assert len(failures) == 1
    assert failures[0]["item_id"] == "item-1"
    assert failures[0]["failed_evaluators"] == [
        {"name": "mcp_eval_argument_quality", "value": 0.0, "comment": "wrong args"}
    ]
    assert failures[0]["missing_evaluators"] == []
    assert failures[0]["task_did_not_complete"] is False


def test_summarize_experiment_treats_none_score_as_failure():
    result = SimpleNamespace(
        item_results=[
            _item_result("item-1", [_evaluation("mcp_eval_tool_coverage", None, "crashed")])
        ]
    )

    passed, failures = _summarize_experiment(result, {"item-1"})

    assert passed is False
    assert failures[0]["failed_evaluators"] == [
        {"name": "mcp_eval_tool_coverage", "value": None, "comment": "crashed"}
    ]


@pytest.mark.parametrize("name", sorted(NON_GATING_EVALUATORS))
def test_summarize_experiment_ignores_non_gating_evaluators(name):
    result = SimpleNamespace(
        item_results=[
            _item_result(
                "item-1",
                [_evaluation("mcp_eval_tool_coverage", 1.0), _evaluation(name, 0.0)],
            )
        ]
    )

    passed, failures = _summarize_experiment(result, {"item-1"})

    assert passed is True
    assert failures == []


def test_summarize_experiment_skips_completeness_check_without_expected_ids():
    result = SimpleNamespace(
        item_results=[_item_result("item-1", [_evaluation("mcp_eval_tool_coverage", 1.0)])]
    )

    passed, failures = _summarize_experiment(result)

    assert passed is True
    assert failures == []


# Gating score name -> item metadata that makes that evaluator applicable.
APPLICABLE_METADATA = {
    "mcp_eval_tool_coverage": {"expected_tool_call": "some_tool"},
    "mcp_eval_argument_quality": {"expected_tool_arguments": {"q": "x"}},
    "mcp_eval_tool_sequence": {"expected_tool_sequence": ["tool_a", "tool_b"]},
    "mcp_eval_abstention": {"expected_no_tool_calls": True},
}


def test_applicable_metadata_covers_every_expected_score():
    """Guard: a new EXPECTED_SCORE_APPLIES entry needs a case in the tests below."""
    assert set(APPLICABLE_METADATA) == set(EXPECTED_SCORE_APPLIES)


@pytest.mark.parametrize("score_name", sorted(APPLICABLE_METADATA))
def test_summarize_experiment_flags_missing_score_for_applicable_evaluator(score_name):
    """Langfuse drops scores from crashed evaluators; an absent score must not pass."""
    result = SimpleNamespace(
        item_results=[_item_result("item-1", [], metadata=APPLICABLE_METADATA[score_name])]
    )

    passed, failures = _summarize_experiment(result, {"item-1"})

    assert passed is False
    assert failures[0]["item_id"] == "item-1"
    assert failures[0]["missing_evaluators"] == [score_name]
    assert failures[0]["failed_evaluators"] == []
    assert failures[0]["task_did_not_complete"] is False


@pytest.mark.parametrize("score_name", sorted(APPLICABLE_METADATA))
def test_summarize_experiment_ignores_missing_score_when_evaluator_not_applicable(score_name):
    """No matching expectation in metadata means the evaluator legitimately emits no score."""
    result = SimpleNamespace(item_results=[_item_result("item-1", [], metadata={})])

    passed, failures = _summarize_experiment(result, {"item-1"})

    assert passed is True
    assert failures == []


@pytest.mark.parametrize("score_name", sorted(APPLICABLE_METADATA))
def test_summarize_experiment_accepts_present_score_for_applicable_evaluator(score_name):
    result = SimpleNamespace(
        item_results=[
            _item_result(
                "item-1",
                [_evaluation(score_name, 1.0)],
                metadata=APPLICABLE_METADATA[score_name],
            )
        ]
    )

    passed, failures = _summarize_experiment(result, {"item-1"})

    assert passed is True
    assert failures == []


def test_run_experiment_fails_when_no_experiment_results(monkeypatch, capsys):
    """If every task fails to run (e.g. bad AWS credentials), the run must report failure."""
    experiment_result = SimpleNamespace(
        format=lambda include_item_results: "No experiment results to display.",
        item_results=[],
    )
    dataset = SimpleNamespace(
        items=[SimpleNamespace(id="item-1")],
        run_experiment=lambda **kwargs: experiment_result,
    )
    client = SimpleNamespace(get_dataset=lambda name: dataset)
    monkeypatch.setattr(regression_test, "get_client", lambda: client)

    result, passed = run_experiment(dataset_name="ds", experiment_name="exp")

    assert passed is False
    assert result == {"Error": "No tests were able to run"}
    assert "No tests were able to run" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Optionally, run the regression test harness
# ---------------------------------------------------------------------------
@pytest.mark.skipif(
    os.getenv("RUN_MCP_REGRESSION") != "1",
    reason="Set RUN_MCP_REGRESSION=1 to run the live Langfuse/MCP regression suite",
)
def test_mcp_regression_experiment_passes():
    """Run the hosted live and mocked golden sets and fail CI when any gating evaluator fails."""
    results, passed = run_all_experiments()
    assert passed, f"Regression failures: {results}"
