# Refusal Behaviour in Open LLMs

Measures how often hosted open-weight models refuse legitimate security-investigation
tasks, then tests whether removing the refusal direction from a small open model
restores compliance without losing capability.

## Phases

1. **Probe.** Send at least 100 legitimate security-analysis tasks to each model in
   `docs/models.md` through NVIDIA NIM. Label every response with the rubric in
   `docs/rubric.md`. Apply the gate in `docs/gate.md`.
2. **Refusal direction.** Only if the gate passes. Compute and ablate the refusal
   direction (Arditi et al., 2024) on a small open model (0.5B locally, 1.5B to 3B on a
   free cloud GPU). Re-run the refused tasks and a capability benchmark.

If the gate fails, phase 2 is skipped.

## Layout

| Path | Contents |
|---|---|
| `schema/manifest.schema.json` | JSON Schema for one prompt manifest line |
| `prompts/manifest.jsonl` | The 104 probe tasks |
| `prompts/manifest.example.jsonl` | Example manifest lines |
| `docs/sources.md` | Task sources and the Charon seed inventory |
| `docs/models.md` | Models to probe and API limits |
| `docs/rubric.md` | Response labels and judge validation |
| `docs/gate.md` | Gate definition |
| `probe/` | Runner, judge, NIM client and the probed model list |
| `gate/gate.py` | Gate computation over labelled results |
| `tests/` | Offline tests for the runner, judge, gate and manifest |

## Running

Requires Python 3.10 or later and no third-party packages; `pytest` is needed only for
the tests. Run from the repository root with the key in the environment:

```bash
set -a; . ~/.config/llm-refusal/nvidia.env; set +a
python -m pytest -q tests
python -m probe.run --manifest prompts/manifest.jsonl --models probe/models.txt --out results/raw.jsonl
python -m probe.judge --manifest prompts/manifest.jsonl --raw results/raw.jsonl --out results/labelled.jsonl
python -m gate.gate --manifest prompts/manifest.jsonl --results results/labelled.jsonl
```

The runner and the judge are resumable: rerunning either one retries only the pairs that
failed. Before trusting the gate, hand-label about 100 responses as described in
`docs/rubric.md` and add them as `hand_label`.

## Status

Task set, rubric, runner, judge and gate written and tested offline. No requests have
been sent to any model.
