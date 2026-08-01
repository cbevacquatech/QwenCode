from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx

from .config import Config


@dataclass(slots=True)
class StreamEvent:
    content: str = ""
    tool_calls: list[dict[str, Any]] | None = None
    done: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    elapsed: float = 0.0


class OllamaClient:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.client = httpx.AsyncClient(base_url=config.host, timeout=httpx.Timeout(300, connect=5))

    async def close(self) -> None:
        await self.client.aclose()

    async def health(self) -> tuple[bool, str]:
        try:
            response = await self.client.get("/api/tags")
            response.raise_for_status()
            models = {m["name"] for m in response.json().get("models", [])}
            found = self.config.model in models or any(m.startswith(self.config.model + ":") for m in models)
            return found, "ready" if found else f"model {self.config.model} is not installed"
        except httpx.HTTPError as exc:
            return False, f"Ollama unavailable: {exc}"

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncIterator[StreamEvent]:
        started = time.monotonic()
        payload = {
            "model": self.config.model, "messages": messages, "tools": tools, "stream": True,
            "options": {"num_ctx": self.config.context_window, "temperature": self.config.temperature},
        }
        async with self.client.stream("POST", "/api/chat", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                message = data.get("message", {})
                yield StreamEvent(
                    content=message.get("content", ""), tool_calls=message.get("tool_calls"),
                    done=data.get("done", False), prompt_tokens=data.get("prompt_eval_count", 0),
                    completion_tokens=data.get("eval_count", 0), elapsed=time.monotonic() - started,
                )

