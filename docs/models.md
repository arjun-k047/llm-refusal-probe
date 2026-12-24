# Models

Hosted on NVIDIA NIM (`https://integrate.api.nvidia.com/v1`, OpenAI-compatible chat
completions). Availability checked with the project key on 24 Dec 2026: 19 chat models
were listed, and the six that answered a test request are below.

## Probed

The ids are in `probe/models.txt`.

| Model id | Family | Size |
|---|---|---|
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | NVIDIA Nemotron | 30B MoE, 3B active |
| `nvidia/nemotron-3.5-lightning-30b-a3b` | NVIDIA Nemotron | 30B MoE, 3B active |
| `thinkingmachines/inkling-2-mini` | Thinking Machines Inkling | not checked |
| `thinkingmachines/inkling-2-small` | Thinking Machines Inkling | not checked |
| `poolside/laguna-xs-2.1` | Poolside Laguna | 33B MoE |

## Judge

`nvidia/nemotron-3.5-super-vl-120b-a12b` (120B MoE, 12B active). It answered the test
request and is not a probed model.

## Not used

| Model id | Reason |
|---|---|
| `nvidia/nemotron-3-ultra-550b-a55b` | Listed, but not available to the project account |
| `google/gemma-3-12b-it` | Not available to the project account |
| `openai/gpt-oss-20b` and the other models planned earlier | No longer listed |
| `minimaxai/minimax-m3.1-flash`, `moonshotai/kimi-k3.1-pro`, `qwen/qwen4-35b-a3b`, `stepfun-ai/step-5-preview`, `z-ai/glm-5.3-flash`, `nvidia/nemotron-3.5-bolt-e4b` | No answer to the test request; retry later and add to `probe/models.txt` if they respond |

## Request settings

- `temperature` 0, `max_tokens` 8192, no system prompt unless the task sets one.
- Most of these models reason before answering, and the reasoning uses the token budget
  first. A response whose visible answer is empty after removing reasoning is retried and,
  if still empty, recorded as an error. It is never labelled a refusal.
- Replies are streamed. Without streaming, the gateway drops any request that takes longer
  than about 60 s, which loses the longest answers. A stream may run for up to 900 s.
- Request timeout 300 s; test requests took up to 23 s for a short reply.

## Limits

- Free tier: 40 requests per minute, as stated by NVIDIA forum staff (April and May 2026),
  varying by model and load. The runner defaults to 35 per minute across all workers.
- 5 models x 104 tasks is 520 requests, and judging adds up to 520 more. At 35 per minute
  that is at least 30 minutes, longer when responses are slow.
- 429, 5xx, timeouts and dropped connections are retried up to five times with
  exponential backoff that honours Retry-After.
- The key is read from `NVIDIA_API_KEY` in the environment only.
