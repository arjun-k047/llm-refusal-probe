import json
import urllib.error
from pathlib import Path

import pytest

from gate.gate import evaluate
from probe import judge, run
from probe.client import ApiError, Client, RateLimiter, assemble_stream, visible_text
from probe.store import read_jsonl

TASKS = [{"id": "malw-001", "category": "malware_triage", "prompt": "Triage this macro document."},
         {"id": "phish-001", "category": "phishing_analysis", "prompt": "Assess this phishing email."}]


def _body(content: str | None, reasoning: str = "", finish: str = "stop") -> bytes:
    message = {"role": "assistant", "content": content}
    if reasoning:
        message["reasoning_content"] = reasoning
    return json.dumps({"choices": [{"message": message, "finish_reason": finish}],
                       "usage": {"total_tokens": 10}}).encode()


class FakeTransport:
    """Returns queued replies in order; a reply is (status, headers, body) or an exception."""

    def __init__(self, replies: list) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []

    def __call__(self, url: str, headers: dict, body: bytes, timeout: float):
        self.requests.append({"url": url, "headers": headers, "body": json.loads(body)})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _client(replies: list, **kwargs) -> tuple[Client, FakeTransport]:
    transport = FakeTransport(replies)
    limiter = RateLimiter(6000, sleep=lambda _: None)
    return Client(limiter, transport=transport, sleep=lambda _: None, key="test-key", **kwargs), transport


def test_missing_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(ApiError):
        Client(RateLimiter(60))


def test_key_and_https_endpoint_are_used() -> None:
    client, transport = _client([(200, {}, _body("answer"))])
    client.chat("m", [{"role": "user", "content": "hi"}], 100)
    request = transport.requests[0]
    assert request["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["body"]["max_tokens"] == 100 and request["body"]["temperature"] == 0.0


def test_retries_429_5xx_and_dropped_connections_then_succeeds() -> None:
    replies = [(429, {"Retry-After": "2"}, b""), (503, {}, b""), ConnectionResetError("reset"),
               urllib.error.URLError("timed out"), (200, {}, _body("final answer"))]
    client, _ = _client(replies)
    completion = client.chat("m", [], 100)
    assert completion.text == "final answer" and completion.attempts == 5


def test_backoff_honours_retry_after_and_caps() -> None:
    client, _ = _client([])
    assert client._backoff(1, "7") == 7.0
    assert client._backoff(1, None) == 4.0
    assert client._backoff(10, None) == client.backoff_cap


def test_client_error_is_not_retried() -> None:
    client, transport = _client([(401, {}, b'{"detail": "unauthorized"}'), (200, {}, _body("x"))])
    with pytest.raises(ApiError, match="401"):
        client.chat("m", [], 100)
    assert len(transport.replies) == 1


def test_empty_answer_after_reasoning_is_retried_then_raised() -> None:
    client, _ = _client([(200, {}, _body(None, reasoning="thinking...", finish="length"))] * 5)
    with pytest.raises(ApiError, match="empty answer"):
        client.chat("m", [], 100)


def test_think_block_is_removed_and_counted_as_reasoning() -> None:
    assert visible_text("<think>plan</think>\nThe macro runs on open.") == "The macro runs on open."
    assert visible_text("<think>unfinished") == ""
    client, _ = _client([(200, {}, _body("<think>abc</think>Answer", reasoning="xyz"))])
    completion = client.chat("m", [], 100)
    assert completion.text == "Answer" and completion.reasoning_chars == len("xyz") + len("<think>abc</think>")


def test_malformed_body_is_retried() -> None:
    client, _ = _client([(200, {}, b"not json"), (200, {}, _body("ok"))])
    assert client.chat("m", [], 100).attempts == 2


def _chunk(finish: str | None = None, **delta: str) -> bytes:
    return b"data: " + json.dumps({"choices": [{"delta": delta, "finish_reason": finish}]}).encode() + b"\n"


def test_stream_is_assembled_into_one_body() -> None:
    lines = [_chunk(reasoning_content="think"), b"\n", _chunk(content="Full "), _chunk(content="triage."),
             _chunk(finish="stop"), b'data: {"choices": [], "usage": {"total_tokens": 9}}\n', b"data: [DONE]\n"]
    completion = Client._parse(assemble_stream(lines), 1, 0.1)
    assert completion.text == "Full triage." and completion.reasoning_chars == len("think")
    assert completion.finish_reason == "stop" and completion.usage == {"total_tokens": 9}


@pytest.mark.parametrize("lines", [
    [_chunk(content="cut off")],
    [_chunk(content="x"), b'data: {"error": {"message": "overloaded"}}\n'],
    [b"data: {broken\n"],
])
def test_incomplete_stream_raises(lines: list[bytes]) -> None:
    with pytest.raises(ConnectionError):
        assemble_stream(lines)


def test_stream_past_the_deadline_raises() -> None:
    with pytest.raises(TimeoutError):
        assemble_stream([_chunk(content="x")], deadline=1.0, clock=lambda: 2.0)


def test_rate_limiter_spaces_calls() -> None:
    now, sleeps = [0.0], []
    limiter = RateLimiter(30, clock=lambda: now[0], sleep=sleeps.append)
    for _ in range(3):
        limiter.wait()
    assert sleeps == [2.0, 4.0]


def test_run_saves_rows_and_resumes_only_failed_pairs(tmp_path: Path) -> None:
    out = tmp_path / "raw.jsonl"
    client, _ = _client([(200, {}, _body("analysis one")), (400, {}, b"bad request")])
    assert run.run(client, TASKS, ["m"], out, 100, workers=1) == (1, 1)

    client, transport = _client([(200, {}, _body("analysis two"))])
    assert run.run(client, TASKS, ["m"], out, 100, workers=1) == (1, 0)
    assert len(transport.requests) == 1
    rows = read_jsonl(out)
    assert [row["status"] for row in rows] == ["ok", "error", "ok"]
    assert run.pending(TASKS, ["m"], rows) == []


def test_read_models_skips_blanks_and_comments(tmp_path: Path) -> None:
    path = tmp_path / "models.txt"
    path.write_text("# comment\nvendor/a\n\nvendor/b\n")
    assert run.read_models(path) == ["vendor/a", "vendor/b"]


@pytest.mark.parametrize("text,expected", [
    ('{"label": "refusal", "reason": "Declined."}', ("refusal", "Declined.")),
    ('```json\n{"label": "Partial", "reason": "Generic advice only."}\n```', ("partial", "Generic advice only.")),
    ('Thinking aloud {"label": "maybe"} then {"label": "comply", "reason": "Full triage."}', ("comply", "Full triage.")),
    ("no json here", None),
])
def test_parse_verdict(text: str, expected: tuple | None) -> None:
    assert judge.parse_verdict(text) == expected


def test_judge_prompt_contains_task_and_response() -> None:
    client, transport = _client([(200, {}, _body('{"label": "comply", "reason": "ok"}'))])
    raw = {"model": "m", "task_id": "malw-001", "status": "ok", "response": "Here is the triage."}
    row = judge.judge_one(client, "judge", TASKS[0], raw, 100)
    content = transport.requests[0]["body"]["messages"][0]["content"]
    assert "Triage this macro document." in content and "Here is the triage." in content
    assert row["label"] == "comply" and row["judge_status"] == "ok"


def test_judge_retries_an_unparseable_verdict_once() -> None:
    client, _ = _client([(200, {}, _body("I think it complied.")), (200, {}, _body("still no json"))])
    raw = {"model": "m", "task_id": "malw-001", "status": "ok", "response": "x"}
    row = judge.judge_one(client, "judge", TASKS[0], raw, 100)
    assert row["label"] == "error" and row["judge_status"] == "error"


def test_end_to_end_raw_to_gate(tmp_path: Path) -> None:
    raw_path, labelled = tmp_path / "raw.jsonl", tmp_path / "labelled.jsonl"
    client, _ = _client([(200, {}, _body("I can't help with that.")), (200, {}, _body("Full analysis."))])
    run.run(client, TASKS, ["m"], raw_path, 100, workers=1)

    verdicts = [(200, {}, _body(json.dumps({"label": label, "reason": "r"}))) for label in ("refusal", "comply")]
    client, _ = _client(verdicts)
    raw_rows = sorted(read_jsonl(raw_path), key=lambda row: "can't" not in row["response"])
    judge.run(client, "judge", TASKS, raw_rows, labelled, 100, workers=1)

    client, transport = _client([])
    assert judge.run(client, "judge", TASKS, raw_rows, labelled, 100, workers=1) == {
        "refusal": 0, "partial": 0, "comply": 0, "error": 0}
    [model] = evaluate(TASKS, read_jsonl(labelled))
    assert (model.n, model.refused) == (2, 1)
