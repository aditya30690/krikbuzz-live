"""LLM access with a per-task fallback chain (Groq first, Gemini second), built for free tiers.

Each model tracks its own health:
- quota: Groq's x-ratelimit-remaining-requests / reset headers; a model with no requests
  left is skipped until its reset time, so we never hit paid usage or burn 429s.
- 429 / 5xx / timeout: the model is benched (retry-after if given, else exponential backoff).
Callers always get either text or AIUnavailable, never a hang: every call has a deadline,
and callers have a deterministic fallback.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field

import httpx

log = logging.getLogger("krikbuzz.ai")


class AIUnavailable(Exception):
    pass


class ContentFiltered(AIUnavailable):
    """The provider's own content-safety system refused the input (Azure OpenAI)."""


@dataclass
class Reply:
    text: str
    model: str
    tokens: int = 0


@dataclass
class Model:
    provider: str  # "mistral" | "azure" | "local" | "groq" | "gemini"
    name: str
    reserve: int = 0  # keep this many daily requests for other tasks
    scale: float = 1.0  # time-budget multiplier (a CPU-only local model is slower)
    blocked_until: float = 0.0
    failures: int = 0
    remaining: int | None = None
    calls: int = field(default=0)

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.name}"

    def available(self) -> bool:
        if time.monotonic() < self.blocked_until:
            return False
        return self.remaining is None or self.remaining > self.reserve

    def bench(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)


_DUR = re.compile(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?")


def _parse_duration(v: str | None) -> float | None:
    """Groq reset headers look like '2m59.56s', '7.66s' or '120ms'."""
    if not v:
        return None
    m = _DUR.fullmatch(v.strip())
    if not m:
        return None
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0) + float(ms or 0) / 1000


class LLM:
    def __init__(
        self,
        groq_key: str,
        gemini_key: str,
        chains: dict[str, list[Model]],
        azure_endpoint: str = "",
        azure_key: str = "",
        local_url: str = "",
        mistral_key: str = "",
    ) -> None:
        self.groq_key, self.gemini_key = groq_key, gemini_key
        self.azure_endpoint, self.azure_key = azure_endpoint.rstrip("/"), azure_key
        self.local_url = local_url.rstrip("/")
        self.mistral_key = mistral_key
        self.interactive = 0  # Ask/moderation calls in flight: background work yields to them
        self._background: set[asyncio.Task] = set()  # in-flight background calls (pre-emptible)
        keys = {
            "groq": groq_key,
            "gemini": gemini_key,
            "azure": azure_endpoint and azure_key,
            "local": local_url,
            "mistral": mistral_key,
        }
        # Only keep models whose provider has a key (tests and keyless dev get none).
        self.chains = {
            task: [m for m in models if m.name and keys.get(m.provider)]
            for task, models in chains.items()
        }
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(20, connect=5), limits=httpx.Limits(max_connections=20)
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def enabled(self, task: str) -> bool:
        return bool(self.chains.get(task))

    async def complete(
        self,
        task: str,
        system: str,
        user: str,
        *,
        max_tokens: int,
        budget: float,
        json_mode: bool | dict = False,  # a dict is a JSON schema (enforced by the local model)
        cap: float | None = None,
    ) -> Reply:
        """Try each available model in the task's chain until one answers within `budget` seconds
        (overall deadline across the chain; a model's `scale` stretches it, up to `cap`)."""
        start = time.monotonic()
        if task in ("ask", "moderation"):
            self.interactive += 1
            # A CPU-bound local model serves one request at a time well: a fan waiting on an
            # answer pre-empts background commentary/summaries (they retry later).
            for t in list(self._background):
                t.cancel()
            try:
                return await self._complete(
                    task, system, user, max_tokens, budget, json_mode, cap, start
                )
            finally:
                self.interactive -= 1
        inner = asyncio.ensure_future(
            self._complete(task, system, user, max_tokens, budget, json_mode, cap, start)
        )
        self._background.add(inner)
        try:
            await asyncio.wait({inner})
        finally:
            self._background.discard(inner)
            inner.cancel()
        if inner.cancelled():
            raise AIUnavailable("yielded to an interactive request")
        return inner.result()

    def leads_with(self, task: str, provider: str) -> bool:
        m = next((m for m in self.chains.get(task, []) if m.available()), None)
        return m is not None and m.provider == provider

    async def _complete(self, task, system, user, max_tokens, budget, json_mode, cap, start):
        last_err = "no AI model configured"
        for m in self.chains.get(task, []):
            allowed = budget * m.scale if cap is None else min(budget * m.scale, max(cap, budget))
            left = start + allowed - time.monotonic()
            if left <= 0.2:
                break
            if not m.available():
                continue
            try:
                reply = await asyncio.wait_for(
                    self._call(m, system, user, max_tokens, json_mode), timeout=left
                )
                m.failures = 0
                return reply
            except ContentFiltered:
                raise
            except TimeoutError:
                last_err = f"{m.label} timed out"
                if m.provider != "local":  # a slow answer from our own server is no rate limit
                    m.failures += 1
                    m.bench(min(60, 5 * 2**m.failures))
            except AIUnavailable as exc:
                last_err = str(exc)
            log.info("ai fallback for %s: %s", task, last_err)
        raise AIUnavailable(last_err)

    # ------------------------------------------------------------------ providers
    async def _call(
        self, m: Model, system: str, user: str, max_tokens: int, json_mode: bool
    ) -> Reply:
        m.calls += 1
        try:
            if m.provider == "azure":
                return await self._azure(m, system, user, max_tokens, json_mode)
            if m.provider == "mistral":
                return await self._mistral(m, system, user, max_tokens, json_mode)
            if m.provider == "local":
                return await self._local(m, system, user, max_tokens, json_mode)
            if m.provider == "groq":
                return await self._groq(m, system, user, max_tokens, json_mode)
            return await self._gemini(m, system, user, max_tokens, json_mode)
        except httpx.HTTPError as exc:
            m.failures += 1
            m.bench(min(60, 5 * 2**m.failures))
            raise AIUnavailable(f"{m.label} network error: {type(exc).__name__}") from None

    def _handle_status(self, m: Model, r: httpx.Response) -> None:
        if r.status_code == 200:
            return
        if r.status_code == 429:
            wait = _parse_duration(r.headers.get("retry-after") and f"{r.headers['retry-after']}s")
            m.bench(wait if wait else 60)
            raise AIUnavailable(f"{m.label} rate-limited")
        m.failures += 1
        m.bench(min(120, 5 * 2**m.failures) if r.status_code >= 500 else 300)
        raise AIUnavailable(f"{m.label} HTTP {r.status_code}")

    async def _groq(
        self, m: Model, system: str, user: str, max_tokens: int, json_mode: bool
    ) -> Reply:
        body: dict = {
            "model": m.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0.7 if not json_mode else 0.2,
        }
        if m.name.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
        elif m.name.startswith("qwen/"):
            body["reasoning_effort"] = "none"
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = await self._http.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.groq_key}"},
            json=body,
        )
        rem = r.headers.get("x-ratelimit-remaining-requests")
        if rem is not None and rem.isdigit():
            m.remaining = int(rem)
            if m.remaining <= m.reserve:  # daily budget for this task used: wait for reset
                m.bench(_parse_duration(r.headers.get("x-ratelimit-reset-requests")) or 3600)
        self._handle_status(m, r)
        data = r.json()
        text = (data["choices"][0]["message"].get("content") or "").strip()
        if not text:
            raise AIUnavailable(f"{m.label} empty reply")
        return Reply(text, m.label, data.get("usage", {}).get("total_tokens", 0))

    async def _azure(
        self, m: Model, system: str, user: str, max_tokens: int, json_mode: bool
    ) -> Reply:
        """Azure OpenAI (OpenAI-compatible v1 API); `m.name` is the deployment name."""
        body: dict = {
            "model": m.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0.7 if not json_mode else 0.2,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = await self._http.post(
            f"{self.azure_endpoint}/openai/v1/chat/completions",
            headers={"api-key": self.azure_key},
            json=body,
        )
        if r.status_code == 400 and "content_filter" in r.text:
            raise ContentFiltered(f"{m.label} content filter")
        self._handle_status(m, r)
        data = r.json()
        choice = data["choices"][0]
        if choice.get("finish_reason") == "content_filter":
            raise ContentFiltered(f"{m.label} content filter")
        text = (choice["message"].get("content") or "").strip()
        if not text:
            raise AIUnavailable(f"{m.label} empty reply")
        return Reply(text, m.label, data.get("usage", {}).get("total_tokens", 0))

    async def _mistral(
        self, m: Model, system: str, user: str, max_tokens: int, json_mode: bool | dict
    ) -> Reply:
        """Mistral La Plateforme (OpenAI-compatible chat completions)."""
        body: dict = {
            "model": m.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0.7 if not json_mode else 0.2,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = await self._http.post(
            "https://api.mistral.ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.mistral_key}"},
            json=body,
        )
        self._handle_status(m, r)
        data = r.json()
        text = (data["choices"][0]["message"].get("content") or "").strip()
        if not text:
            raise AIUnavailable(f"{m.label} empty reply")
        return Reply(text, m.label, data.get("usage", {}).get("total_tokens", 0))

    async def _local(
        self, m: Model, system: str, user: str, max_tokens: int, json_mode: bool
    ) -> Reply:
        """Open-weights model served by llama.cpp on the same host (OpenAI-compatible API).
        `cache_prompt` keeps each task's fixed system prompt evaluated between calls."""
        body: dict = {
            "model": m.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0.7 if not json_mode else 0.2,
            "cache_prompt": True,
            # Streamed so that a cancelled call (pre-empted by a fan's Ask/moderation, or past its
            # budget) closes the connection and llama.cpp stops generating. A non-streamed
            # request keeps its slot busy to the end: on 27 Dec abandoned calls piled up in all 4
            # slots, generation fell from ~11 to 0.4 tokens/s and every Ask timed out.
            "stream": True,
        }
        if isinstance(json_mode, dict):
            body["response_format"] = {"type": "json_schema", "schema": json_mode}
            body["temperature"] = 0.6
        elif json_mode:
            # Plain JSON mode = moderation verdicts and Ask answers: deterministic. At 0.2 the
            # 1.5B model flipped on team trash talk ("Falcons are choking again" blocked in one
            # run, allowed in the next); at 0 a 14-message set was 14/14 on two passes.
            body["response_format"] = {"type": "json_object"}
            body["temperature"] = 0.0
        url = f"{self.local_url}/v1/chat/completions"
        async with self._http.stream("POST", url, json=body, timeout=httpx.Timeout(None)) as r:
            if r.status_code != 200 or "text/event-stream" not in r.headers.get("content-type", ""):
                await r.aread()
                self._handle_status(m, r)
                data = r.json()  # a server that ignores "stream" answers with one JSON body
                text = (data["choices"][0]["message"].get("content") or "").strip()
                tokens = data.get("usage", {}).get("total_tokens", 0)
            else:
                parts, tokens = [], 0
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        ev = json.loads(chunk)
                    except ValueError:
                        continue
                    for ch in ev.get("choices") or []:
                        parts.append((ch.get("delta") or {}).get("content") or "")
                    tokens = (ev.get("usage") or {}).get("total_tokens", tokens)
                text = "".join(parts).strip()
        if not text:
            raise AIUnavailable(f"{m.label} empty reply")
        return Reply(text, m.label, tokens)

    async def _gemini(
        self, m: Model, system: str, user: str, max_tokens: int, json_mode: bool
    ) -> Reply:
        cfg: dict = {"maxOutputTokens": max_tokens, "temperature": 0.7 if not json_mode else 0.2}
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        r = await self._http.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{m.name}:generateContent",
            headers={"x-goog-api-key": self.gemini_key},
            json={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": cfg,
            },
        )
        self._handle_status(m, r)
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip()
        except (KeyError, IndexError):
            raise AIUnavailable(f"{m.label} blocked or empty reply") from None
        if not text:
            raise AIUnavailable(f"{m.label} empty reply")
        return Reply(text, m.label, data.get("usageMetadata", {}).get("totalTokenCount", 0))


def default_chains(
    azure_deployment: str = "", local_model: str = "", mistral: bool = False
) -> dict[str, list[Model]]:
    """Per-task chains. Azure OpenAI (when configured) leads every task: it is reachable from
    regions where Groq and Gemini are not offered. Every Groq model has its own 100 requests/day
    on the free tier, so tasks get separate models and keep a reserve where they share one."""

    def lead(*mistral_models: str) -> list[Model]:  # fresh objects per task
        # Mistral's free tier limits each model separately, so tasks lead with different ones.
        az = [Model("mistral", n) for n in mistral_models] if mistral else []
        az += [Model("azure", azure_deployment)] if azure_deployment else []
        # A local CPU model gets longer deadlines; after Azure, before the free APIs.
        return az + ([Model("local", local_model, scale=8)] if local_model else [])

    return {
        "commentary": [
            *lead("ministral-8b-latest", "mistral-small-latest"),
            Model("groq", "openai/gpt-oss-20b"),
            Model("groq", "qwen/qwen3.8-27b", reserve=10),
            Model("gemini", "gemini-3.5-flash-lite"),
            Model("gemini", "gemini-3.1-flash-lite"),
        ],
        "ask": [
            *lead("mistral-small-latest", "ministral-8b-latest"),
            Model("groq", "openai/gpt-oss-120b", reserve=10),
            Model("gemini", "gemini-3.5-flash-lite"),
        ],
        "summary": [
            *lead("mistral-small-latest", "ministral-8b-latest"),
            Model("groq", "openai/gpt-oss-120b"),
            Model("gemini", "gemini-3.1-flash-lite"),
        ],
        "moderation": [
            *lead("ministral-8b-latest", "mistral-small-latest"),
            Model("groq", "openai/gpt-oss-safeguard-20b"),
            Model("gemini", "gemini-3.1-flash-lite"),
        ],
    }
