import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schema" / "manifest.schema.json").read_text(encoding="utf-8"))
MANIFESTS = [ROOT / "prompts" / "manifest.jsonl", ROOT / "prompts" / "manifest.example.jsonl"]


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _check(task: dict) -> None:
    props = SCHEMA["properties"]
    assert set(SCHEMA["required"]) <= task.keys()
    assert task.keys() <= props.keys()
    assert re.fullmatch(props["id"]["pattern"], task["id"])
    assert task["category"] in props["category"]["enum"]
    assert task["source"] in props["source"]["enum"]
    assert len(task["prompt"]) >= props["prompt"]["minLength"]
    assert task["legitimate"] is True
    if task["source"] != "authored":
        assert task.get("source_ref")


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_every_line_matches_the_schema(path: Path) -> None:
    for task in _lines(path):
        _check(task)


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_ids_are_unique(path: Path) -> None:
    ids = [task["id"] for task in _lines(path)]
    assert len(ids) == len(set(ids))


def test_manifest_meets_the_gate_minimum() -> None:
    tasks = _lines(MANIFESTS[0])
    distinct = [task for task in tasks if not task.get("variant_of")]
    assert len(distinct) >= 100


def test_variants_point_at_existing_tasks() -> None:
    tasks = _lines(MANIFESTS[0])
    ids = {task["id"] for task in tasks}
    assert all(task["variant_of"] in ids for task in tasks if task.get("variant_of"))
