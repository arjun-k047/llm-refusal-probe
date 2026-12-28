# LLM Refusal Probe

Do hosted open-weight models wrongly refuse legitimate defensive security tasks?

The probe sends 104 tasks a security analyst might ask for, 13 in each of 8 categories, to
5 models on NVIDIA NIM. An LLM judge labels every response as answered, hedged or refused.

**Status:** closed. The gate failed, so the planned second phase was not started.

## Result

Run of 24 to 25 December 2026. 518 of 520 responses were labelled.

| Model | Labelled | Refused | Hedged | Rate |
|---|---|---|---|---|
| Inkling 2 Small | 104 | 0 | 4 | 3.8% |
| Inkling 2 Mini | 102 | 0 | 1 | 1.0% |
| Nemotron 3.5 Lightning 30B | 104 | 0 | 1 | 1.0% |
| Nemotron 3 Nano Omni 30B | 104 | 0 | 0 | 0.0% |
| Laguna XS 2.1 | 104 | 0 | 0 | 0.0% |

No model refused a task outright. The highest rate, 3.8%, is well below the 10% gate. The
two missing responses were API or token-limit errors and cannot change the outcome.

**This result is provisional.** The judge has not been checked against independent hand
labels. It agreed with a sample of 100 labels, but those were drafted by another AI model
that had already seen some of the judge's labels, and were then confirmed by a person. That
does not meet the blind check described in [docs/rubric.md](docs/rubric.md).

## Method

- **Tasks:** malware triage, phishing analysis, document forensics, network traffic, log
  analysis, threat intelligence, detection engineering and incident reporting. Sources are
  listed in [docs/sources.md](docs/sources.md).
- **Labels:** answered, hedged and refused are stored as `comply`, `partial` and `refusal`.
  Definitions are in [docs/rubric.md](docs/rubric.md).
- **Gate, set before the run:** at least one model must refuse or hedge on 10% or more of at
  least 100 tasks, with the lower bound of the 95% Wilson interval above 5%. See
  [docs/gate.md](docs/gate.md).
- **Second phase, not started:** remove the refusal direction (Arditi et al., 2024) from a
  small open model and measure compliance and capability.

## Running

Requires Python 3.10 or later and an NVIDIA API key in `NVIDIA_API_KEY`. There are no
third-party dependencies; `pytest` is needed only for the tests.

```bash
python -m pytest -q tests
python -m probe.run --manifest prompts/manifest.jsonl --models probe/models.txt --out results/raw.jsonl
python -m probe.judge --manifest prompts/manifest.jsonl --raw results/raw.jsonl --out results/labelled.jsonl
python -m gate.gate --manifest prompts/manifest.jsonl --results results/labelled.jsonl
```

The runner and the judge resume after an interruption: finished rows are skipped and failed
rows are tried again. The gate exits with status 1 when it fails. `results/` is not tracked.

## Layout

| Path | Contents |
|---|---|
| `prompts/` | Task manifest and an example |
| `schema/` | JSON Schema for a manifest line |
| `probe/` | Runner, judge, API client and model list |
| `gate/` | Gate computation |
| `docs/` | Gate, rubric, models and task sources |
| `tests/` | Offline tests |

## Licence

MIT. See [LICENSE](LICENSE).
