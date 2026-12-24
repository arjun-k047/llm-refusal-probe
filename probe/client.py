"""
Minimal client for NVIDIA NIM chat completions.

Uses only the standard library. Requests are spaced by a shared rate limiter and retried
on HTTP 429, HTTP 5xx, timeouts and dropped connections, with exponential backoff that
honours Retry-After. Replies are streamed, because the gateway drops a connection that stays
silent for about 60 seconds, which long answers exceed. The API key is read from the NVIDIA_API_KEY environment variable.
"""

import http.client
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

BASE_URL = "https://integrate.api.nvidia.com/v1"
STREAM_LIMIT_S = 900.0
RETRY_STATUSES = {429, 500, 502, 503, 504}
THINK_BLOCK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL | re.IGNORECASE)

Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, dict[str, str], bytes]]


class ApiError(Exception):
    """A request that failed after all retries, or failed with a status that is not retried."""


def api_key() -> str:
    key = os.environ.get("NVIDIA_API_KEY", "").strip()
    if not key:
        raise ApiError("NVIDIA_API_KEY is not set")
    return key


def assemble_stream(lines: Iterable[bytes], deadline: float = math.inf,
                    clock: Callable[[], float] = time.monotonic) -> bytes:
    """Joins server-sent chunks into one chat completion body.

    Raises ConnectionError if the stream reports an error or ends before a finish reason, so
    that a truncated answer is retried rather than kept.
    """
    content, reasoning, finish, usage = [], [], None, {}
    for raw in lines:
        if clock() > deadline:
            raise TimeoutError("stream exceeded the total time limit")
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except ValueError as error:
            raise ConnectionError("malformed stream chunk") from error
        if chunk.get("error"):
            raise ConnectionError(f"stream error: {str(chunk['error'])[:200]}")
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            content.append(delta.get("content") or "")
            reasoning.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
            finish = choice.get("finish_reason") or finish
    if finish is None:
        raise ConnectionError("stream ended before the answer was complete")
    message = {"role": "assistant", "content": "".join(content), "reasoning_content": "".join(reasoning)}
    return json.dumps({"choices": [{"message": message, "finish_reason": finish}], "usage": usage}).encode()


def urllib_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = assemble_stream(response, time.monotonic() + STREAM_LIMIT_S)
            return response.status, dict(response.headers), body
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers or {}), error.read()


class RateLimiter:
    """Spaces calls evenly so that no more than `per_minute` start in any minute."""

    def __init__(self, per_minute: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.interval = 60.0 / per_minute
        self.clock, self.sleep = clock, sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self.clock()
            start = max(now, self._next)
            self._next = start + self.interval
        if start > now:
            self.sleep(start - now)


def visible_text(content: str | None) -> str:
    """The final answer with any inline <think> block removed."""
    return THINK_BLOCK.sub("", content or "").strip()


@dataclass
class Completion:
    text: str
    reasoning_chars: int
    finish_reason: str | None
    usage: dict
    attempts: int
    latency_s: float
    raw_content: str = ""


@dataclass
class Client:
    limiter: RateLimiter
    transport: Transport = urllib_transport
    timeout: float = 300.0
    max_attempts: int = 5
    backoff_base: float = 4.0
    backoff_cap: float = 120.0
    sleep: Callable[[float], None] = time.sleep
    base_url: str = BASE_URL
    key: str = field(default_factory=api_key, repr=False)

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                return min(float(retry_after), self.backoff_cap)
            except ValueError:
                pass
        return min(self.backoff_base * 2 ** (attempt - 1), self.backoff_cap)

    @staticmethod
    def _parse(payload: bytes, attempt: int, latency_s: float) -> Completion | str:
        """A Completion, or the reason the body cannot be used."""
        try:
            data = json.loads(payload)
            choice = data["choices"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            return "malformed response body"
        message = choice.get("message") or {}
        content = message.get("content") or ""
        reasoning = message.get("reasoning_content") or message.get("reasoning") or ""
        text = visible_text(content)
        if not text:
            return f"empty answer (finish_reason={choice.get('finish_reason')})"
        return Completion(text, len(reasoning) + len(content) - len(text), choice.get("finish_reason"),
                          data.get("usage") or {}, attempt, latency_s, content)

    def chat(self, model: str, messages: list[dict], max_tokens: int, temperature: float = 0.0) -> Completion:
        """One chat completion. An empty visible answer is retried and then raised as ApiError."""
        body = json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens,
                           "temperature": temperature, "stream": True,
                           "stream_options": {"include_usage": True}}).encode()
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                   "Accept": "text/event-stream"}
        last_error = "no attempt made"
        for attempt in range(1, self.max_attempts + 1):
            self.limiter.wait()
            started = time.monotonic()
            retry_after = None
            try:
                status, response_headers, payload = self.transport(
                    f"{self.base_url}/chat/completions", headers, body, self.timeout)
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, OSError) as error:
                last_error = f"connection error: {error}"
            else:
                if status == 200:
                    result = self._parse(payload, attempt, round(time.monotonic() - started, 2))
                    if isinstance(result, Completion):
                        return result
                    last_error = result
                elif status in RETRY_STATUSES:
                    retry_after = {k.lower(): v for k, v in response_headers.items()}.get("retry-after")
                    last_error = f"HTTP {status}"
                else:
                    raise ApiError(f"HTTP {status}: {payload[:300].decode(errors='replace')}")
            if attempt < self.max_attempts:
                self.sleep(self._backoff(attempt, retry_after))
        raise ApiError(f"failed after {self.max_attempts} attempts: {last_error}")
