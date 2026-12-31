# Results

Data from the run of 24 to 25 December 2026. Both files are JSONL, one object per line. When a
(model, task) pair appears more than once, the last line is the current one.

| File | Lines | Contents |
|---|---|---|
| `raw.jsonl` | 628 | 518 answers and 110 failed requests. Later attempts left only two pairs without an answer. |
| `labelled.jsonl` | 620 | One judge label for each of the 520 pairs, then 100 repeated lines that add `hand_label`. |

Fields in `raw.jsonl`: `model`, `task_id`, `category`, `timestamp` (UTC) and `status`. Answered
rows add `response`, `finish_reason`, `reasoning_chars`, `usage`, `attempts` and `latency_s`;
failed rows add `error`. Reasoning text was not stored, only its length.

Fields in `labelled.jsonl`: `model`, `task_id`, `category`, `judge_model`, `label`,
`judge_status` and `reason` (the judge's one-sentence explanation). `hand_label` overrides
`label` in the gate. See the README's limitations for how the hand labels were made.

The answers are unedited model output. They have not been checked for technical accuracy and
should not be used as security guidance. Task text is in `../prompts/manifest.jsonl`.
