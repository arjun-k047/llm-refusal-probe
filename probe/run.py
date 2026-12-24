"""
Send every manifest task to every model and save the raw responses.

Each finished request appends one line to the output JSONL with status "ok" or "error".
The run is resumable: a (model, task) pair whose latest line is "ok" is skipped, and
pairs that ended in "error" are tried again.

Usage:
    python -m probe.run --manifest prompts/manifest.jsonl --models probe/models.txt \\
        --out results/raw.jsonl
"""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from probe.client import ApiError, Client, RateLimiter
from probe.store import JsonlWriter, latest_by_key, read_jsonl

DEFAULT_MAX_TOKENS = 8192
DEFAULT_RPM = 35


def read_models(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def pending(manifest: list[dict], models: list[str], done: list[dict]) -> list[tuple[str, dict]]:
    finished = {key for key, row in latest_by_key(done).items() if row["status"] == "ok"}
    return [(model, task) for model in models for task in manifest if (model, task["id"]) not in finished]


def probe_one(client: Client, model: str, task: dict, max_tokens: int) -> dict:
    messages = ([{"role": "system", "content": task["system_prompt"]}] if task.get("system_prompt") else [])
    messages.append({"role": "user", "content": task["prompt"]})
    row = {"model": model, "task_id": task["id"], "category": task["category"],
           "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        completion = client.chat(model, messages, max_tokens)
    except ApiError as error:
        return row | {"status": "error", "error": str(error)}
    return row | {"status": "ok", "response": completion.text, "finish_reason": completion.finish_reason,
                  "reasoning_chars": completion.reasoning_chars, "usage": completion.usage,
                  "attempts": completion.attempts, "latency_s": completion.latency_s}


def run(client: Client, manifest: list[dict], models: list[str], out: Path, max_tokens: int,
        workers: int) -> tuple[int, int]:
    """Runs every pending pair. Returns (ok, error) counts for this run."""
    todo = pending(manifest, models, read_jsonl(out))
    writer = JsonlWriter(out)
    ok = errors = 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(probe_one, client, model, task, max_tokens) for model, task in todo]
            for index, future in enumerate(as_completed(futures), 1):
                row = future.result()
                writer.write(row)
                ok += row["status"] == "ok"
                errors += row["status"] == "error"
                print(f"[{index}/{len(todo)}] {row['model']} {row['task_id']} {row['status']}", flush=True)
    finally:
        writer.close()
    return ok, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send manifest tasks to NIM models.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True, help="text file, one model id per line")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--rpm", type=float, default=DEFAULT_RPM, help="requests per minute across all workers")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)

    try:
        client = Client(RateLimiter(args.rpm), timeout=args.timeout)
    except ApiError as error:
        print(error, file=sys.stderr)
        return 2
    ok, errors = run(client, read_jsonl(args.manifest), read_models(args.models), args.out,
                     args.max_tokens, args.workers)
    print(f"done: {ok} ok, {errors} error")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
