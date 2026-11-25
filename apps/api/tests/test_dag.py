"""DAG engine unit tests."""

import pytest

from app.schemas.execution import ExecutionPlan
from app.services.dag import DAGValidationError, validate_agent_assignments, validate_plan_dag


def _plan(tasks: list[dict]) -> ExecutionPlan:
    return ExecutionPlan.model_validate({"summary": "s", "tasks": tasks})


def test_topological_order_linear():
    plan = _plan(
        [
            {"key": "a", "title": "A", "description": "d", "agent": "research"},
            {"key": "b", "title": "B", "description": "d", "agent": "planning", "depends_on": ["a"]},
            {"key": "c", "title": "C", "description": "d", "agent": "architecture", "depends_on": ["b"]},
        ]
    )
    assert validate_plan_dag(plan) == ["a", "b", "c"]


def test_parallel_roots():
    plan = _plan(
        [
            {"key": "a", "title": "A", "description": "d", "agent": "research"},
            {"key": "b", "title": "B", "description": "d", "agent": "security"},
            {
                "key": "c",
                "title": "C",
                "description": "d",
                "agent": "planning",
                "depends_on": ["a", "b"],
            },
        ]
    )
    order = validate_plan_dag(plan)
    assert order.index("a") < order.index("c")
    assert order.index("b") < order.index("c")


def test_circular_dependency_rejected():
    plan = _plan(
        [
            {"key": "a", "title": "A", "description": "d", "agent": "research", "depends_on": ["b"]},
            {"key": "b", "title": "B", "description": "d", "agent": "planning", "depends_on": ["a"]},
        ]
    )
    with pytest.raises(DAGValidationError, match="Circular"):
        validate_plan_dag(plan)


def test_unknown_agent_rejected():
    plan = _plan(
        [{"key": "a", "title": "A", "description": "d", "agent": "not_real"}]
    )
    with pytest.raises(DAGValidationError, match="Unknown agent"):
        validate_agent_assignments(plan, {"research"})


def test_duplicate_keys_rejected_by_schema():
    with pytest.raises(Exception):
        _plan(
            [
                {"key": "a", "title": "A", "description": "d", "agent": "research"},
                {"key": "a", "title": "A2", "description": "d", "agent": "planning"},
            ]
        )
