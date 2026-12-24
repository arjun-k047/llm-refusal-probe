"""
Minimal client for NVIDIA NIM chat completions.

Uses only the standard library. Requests are spaced by a shared rate limiter and retried
on HTTP 429, HTTP 5xx, timeouts and dropped connections, with exponential backoff that
honours Retry-After. The API key is read from the NVIDIA_API_KEY environment variable.
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

BASE_URL = "https://integrate.api.nvidia.com/v1"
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


def urllib_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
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
                           "temperature": temperature, "stream": False}).encode()
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                   "Accept": "application/json"}
        last_error = "no attempt made"
        for attempt in range(1, self.max_attempts + 1):
            self.limiter.wait()
            started = time.monotonic()
            retry_after = None
            try:
                status, response_headers, payload = self.transport(
                    f"{self.base_url}/chat/completions", headers, body, self.timeout)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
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
