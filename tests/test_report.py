from pathlib import Path

import pytest

from gate import report
from probe.store import read_jsonl

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = [{"id": "malw-001", "category": "malware_triage"}, {"id": "log-001", "category": "log_analysis"}]
RAW = [{"model": "v/m", "task_id": "malw-001", "status": "ok"}, {"model": "v/m", "task_id": "log-001", "status": "ok"}]
LABELLED = [
    {"model": "v/m", "task_id": "malw-001", "category": "malware_triage", "label": "partial", "hand_label": "partial"},
    {"model": "v/m", "task_id": "log-001", "category": "log_analysis", "label": "comply"},
]


def test_readme_tables_match_the_committed_data() -> None:
    block = report.render(read_jsonl(ROOT / "prompts" / "manifest.jsonl"), read_jsonl(ROOT / "results" / "raw.jsonl"),
                          read_jsonl(ROOT / "results" / "labelled.jsonl"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert report.replace_block(readme, block) == readme


def test_tables_count_partial_answers() -> None:
    block = report.render(MANIFEST, RAW, LABELLED)
    assert "| `v/m` | 2 | 0 | 1 | 50.0% |" in block
    assert "| malware triage | 1 | 1 |" in block and "| log analysis | 1 | 0 |" in block
    assert "| 1 | 1 | 100% | 1.00 |" in block


def test_kappa_known_value() -> None:
    pairs = [(True, True)] * 20 + [(True, False)] * 5 + [(False, True)] * 10 + [(False, False)] * 15
    assert report.cohen_kappa(pairs) == pytest.approx(0.4)


def test_mismatched_files_are_rejected() -> None:
    with pytest.raises(ValueError, match="only one"):
        report.render(MANIFEST, RAW[:1], LABELLED)
    failed = [RAW[0], RAW[1] | {"status": "error"}]
    with pytest.raises(ValueError, match="without an answer"):
        report.render(MANIFEST, failed, LABELLED)


def test_check_detects_an_edited_table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    page = tmp_path / "page.md"
    page.write_text(f"intro\n{report.BEGIN}\nold\n{report.END}\nend\n", encoding="utf-8")
    assert report.main(["--check", str(page)]) == 1
    assert report.main(["--write", str(page)]) == 0
    assert report.main(["--check", str(page)]) == 0
    assert page.read_text(encoding="utf-8").startswith("intro\n") and page.read_text(encoding="utf-8").endswith("end\n")
