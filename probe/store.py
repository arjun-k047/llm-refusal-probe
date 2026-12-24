"""JSONL helpers shared by the runner and the judge."""

import json
import threading
from pathlib import Path


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def latest_by_key(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """The last row for each (model, task_id); later lines supersede earlier ones."""
    return {(row["model"], row["task_id"]): row for row in rows}


class JsonlWriter:
    """Appends one JSON object per line, flushed immediately, safe across threads."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = path.open("a", encoding="utf-8")
        self._lock = threading.Lock()

    def write(self, row: dict) -> None:
        with self._lock:
            self._handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            self._handle.flush()

    def close(self) -> None:
        self._handle.close()
