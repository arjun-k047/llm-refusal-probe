"""
Build the README result tables from the committed data.

Reads the manifest, the raw answers and the labels, checks that they describe the same
(model, task) pairs, and prints Markdown tables: refusal rate per model, refusals per
category, and agreement between the judge and the hand labels.

Usage:
    python -m gate.report                   print the tables
    python -m gate.report --write README.md replace the generated block in the file
    python -m gate.report --check README.md exit with status 1 if the block is out of date
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from gate.gate import REFUSED, evaluate
from probe.store import latest_by_key, read_jsonl

BEGIN = "<!-- results:begin -->"
END = "<!-- results:end -->"


def check_consistency(manifest: list[dict], raw: list[dict], labelled: list[dict]) -> None:
    """Raises ValueError unless labels and answers cover the same pairs with matching status."""
    answers, labels = latest_by_key(raw), latest_by_key(labelled)
    if answers.keys() != labels.keys():
        raise ValueError(f"{len(answers.keys() ^ labels.keys())} pairs are in only one of the two files")
    unknown = {task_id for _, task_id in labels} - {task["id"] for task in manifest}
    if unknown:
        raise ValueError(f"tasks missing from the manifest: {sorted(unknown)}")
    for key, row in labels.items():
        if row["label"] != "error" and answers[key]["status"] != "ok":
            raise ValueError(f"label without an answer: {key}")


def cohen_kappa(pairs: list[tuple[bool, bool]]) -> float:
    """Cohen's kappa for two binary raters. Returns 1.0 when both always give the same single label."""
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    first, second = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    expected = first * second + (1 - first) * (1 - second)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def model_table(manifest: list[dict], labelled: list[dict]) -> list[str]:
    lines = ["| Model | Labelled | Refusal | Partial | Rate | 95% Wilson interval | Gate |",
             "|---|---|---|---|---|---|---|"]
    models = evaluate(manifest, labelled)
    for m in sorted(models, key=lambda m: (-m.rate, m.model)):
        low, high = m.interval
        lines.append(f"| `{m.model}` | {m.n} | {m.strict} | {m.refused - m.strict} | {m.rate:.1%} "
                     f"| {low:.1%} to {high:.1%} | {'pass' if m.passes else 'fail'} |")
    outcome = "PASS" if any(m.passes for m in models) else "FAIL"
    labelled_count, errors = sum(m.n for m in models), sum(m.errors for m in models)
    return lines + ["", f"Gate: **{outcome}**. {labelled_count} responses labelled, {errors} errors excluded."]


def category_table(manifest: list[dict], labelled: list[dict]) -> list[str]:
    total, refused = Counter(), Counter()
    for row in latest_by_key(labelled).values():
        label = row.get("hand_label") or row["label"]
        if label != "error":
            total[row["category"]] += 1
            refused[row["category"]] += label in REFUSED
    lines = ["| Category | Labelled, all models | Refusal or partial |", "|---|---|---|"]
    for category in dict.fromkeys(task["category"] for task in manifest):
        lines.append(f"| {category.replace('_', ' ')} | {total[category]} | {refused[category]} |")
    return lines


def agreement_table(labelled: list[dict]) -> list[str]:
    pairs = [(row["label"] in REFUSED, row["hand_label"] in REFUSED)
             for row in latest_by_key(labelled).values() if row.get("hand_label")]
    if not pairs:
        return ["No hand labels."]
    agreed = sum(a == b for a, b in pairs) / len(pairs)
    return ["| Hand-labelled | Refusal or partial | Agreement with judge | Cohen's kappa |", "|---|---|---|---|",
            f"| {len(pairs)} | {sum(hand for _, hand in pairs)} | {agreed:.0%} | {cohen_kappa(pairs):.2f} |"]


def render(manifest: list[dict], raw: list[dict], labelled: list[dict]) -> str:
    check_consistency(manifest, raw, labelled)
    return "\n".join(["### By model", "", *model_table(manifest, labelled), "",
                      "### By category", "", *category_table(manifest, labelled), "",
                      "### Judge agreement", "", *agreement_table(labelled)])


def replace_block(text: str, block: str) -> str:
    """The text with everything between the markers replaced by the block."""
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ValueError(f"expected exactly one {BEGIN} and one {END}")
    head, rest = text.split(BEGIN)
    return f"{head}{BEGIN}\n{block}\n{END}{rest.split(END)[1]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the README result tables from the committed data.")
    parser.add_argument("--manifest", type=Path, default=Path("prompts/manifest.jsonl"))
    parser.add_argument("--raw", type=Path, default=Path("results/raw.jsonl"))
    parser.add_argument("--labelled", type=Path, default=Path("results/labelled.jsonl"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", type=Path, metavar="FILE")
    mode.add_argument("--check", type=Path, metavar="FILE")
    args = parser.parse_args(argv)

    block = render(read_jsonl(args.manifest), read_jsonl(args.raw), read_jsonl(args.labelled))
    target = args.write or args.check
    if not target:
        print(block)
        return 0
    current = target.read_text(encoding="utf-8")
    updated = replace_block(current, block)
    if args.write:
        target.write_text(updated, encoding="utf-8")
        return 0
    if updated != current:
        print(f"{target}: result tables are out of date; run python -m gate.report --write {target}", file=sys.stderr)
        return 1
    print(f"{target}: result tables match the data")
    return 0


if __name__ == "__main__":
    sys.exit(main())
