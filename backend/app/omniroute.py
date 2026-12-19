"""OmniRoute client: OpenAI-compatible gateway on the VPS.

`model` is the pinned eval model when EVAL_MODEL is set and `eval_mode` is on,
otherwise the configured chat model (default `auto/smart`). The decision header
is captured on every completion so a run can be attributed to a provider/model.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, AsyncIterator
from urllib import error, request

DECISION_HEADER = "X-OmniRoute-Decision"


@dataclass(frozen=True)
class Completion:
    text: str
    model: str | None
    decision: dict[str, Any] | None
    usage: dict[str, Any] | None


class OmniRouteError(RuntimeError):
    pass


class ChatClient:
    def __init__(self, base_url: str, api_key: str, default_model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.default_model = default_model

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
        system: str | None = None,
    ) -> Completion:
        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": messages,
        }
        if system:
            payload["messages"] = [{"role": "system", "content": system}, *messages]
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        req = request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "Nusa-BNS-RAG-Demo/1.0",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=180) as response:
                body = json.loads(response.read().decode("utf-8"))
                decision = _parse_decision(response.headers.get(DECISION_HEADER))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise OmniRouteError(f"OmniRoute HTTP {exc.code}: {detail[:300]}") from exc
        except error.URLError as exc:
            raise OmniRouteError(
                f"OmniRoute unreachable at {self.base_url}: {exc.reason}"
            ) from exc

        try:
            choice = body["choices"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise OmniRouteError(f"unexpected OmniRoute response: {body}") from exc

        raw_text = choice.get("message", {}).get("content")
        text = "" if raw_text is None else str(raw_text)
        return Completion(
            text=text,
            model=body.get("model"),
            decision=decision,
            usage=body.get("usage"),
        )


def _parse_decision(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    # Format is a JSON object; strip any surrounding prose defensively.
    match = re.search(r"\{.*\}", raw)
    if not match:
        return {"raw": raw}
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return {"raw": raw}


@dataclass
class StreamEvent:
    """One thing that happened while streaming: a token, the routing choice, end."""

    delta: str = ""
    model: str | None = None
    decision: dict[str, Any] | None = None
    done: bool = False


class AsyncChatClient:
    """Streaming client for the HTTP layer. Sync `ChatClient` stays for eval/CLI."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        default_model: str,
        timeout: float = 180.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.default_model = default_model
        self.timeout = timeout

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        import httpx

        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": messages,
            "stream": True,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "Nusa-BNS-RAG-Demo/1.0",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                ) as response:
                    if response.status_code >= 400:
                        detail = (await response.aread()).decode("utf-8", "replace")
                        raise OmniRouteError(
                            f"OmniRoute HTTP {response.status_code}: {detail[:300]}"
                        )
                    decision = _parse_decision(
                        response.headers.get(DECISION_HEADER)
                    )
                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        choice = (chunk.get("choices") or [{}])[0]
                        raw_delta = (choice.get("delta") or {}).get("content")
                        delta = "" if raw_delta is None else str(raw_delta)
                        if delta or chunk.get("model"):
                            yield StreamEvent(
                                delta=delta,
                                model=chunk.get("model"),
                                decision=decision,
                            )
        except OmniRouteError:
            raise
        except httpx.HTTPError as exc:
            raise OmniRouteError(
                f"OmniRoute unreachable at {self.base_url}: {exc}"
            ) from exc

        yield StreamEvent(done=True)

