from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from .config import Config
from .ollama import OllamaClient
from .stats import Usage
from .tools import TOOL_DEFINITIONS, ToolError, ToolRunner, parse_arguments


SYSTEM_PROMPT = """You are Qwen Code, an expert coding agent operating in a local workspace.
Inspect relevant files before editing. Use tools to complete tasks, not merely describe changes.
Keep changes focused, preserve existing work, and run relevant tests after edits.
Never access paths outside the workspace. Explain the final result concisely.
The workspace is: {workspace}
"""


@dataclass(slots=True)
class AgentEvent:
    kind: str
    text: str = ""


class Agent:
    def __init__(self, config: Config, client: OllamaClient, runner: ToolRunner) -> None:
        self.config = config
        self.client = client
        self.runner = runner
        self.usage = Usage()
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT.format(workspace=config.workspace)}
        ]

    def reset(self) -> None:
        self.messages = [self.messages[0]]
        self.usage = Usage()

    async def run(self, prompt: str) -> AsyncIterator[AgentEvent]:
        self.messages.append({"role": "user", "content": prompt})
        self.usage.turns += 1
        for _ in range(self.config.max_tool_rounds):
            content = ""
            calls: list[dict[str, Any]] = []
            final = None
            async for event in self.client.chat(self.messages, TOOL_DEFINITIONS):
                if event.content:
                    content += event.content
                    yield AgentEvent("token", event.content)
                if event.tool_calls:
                    calls.extend(event.tool_calls)
                if event.done:
                    final = event
            if final:
                self.usage.add_generation(final.prompt_tokens, final.completion_tokens, final.elapsed)
                yield AgentEvent("stats")
            assistant: dict[str, Any] = {"role": "assistant", "content": content}
            if calls:
                assistant["tool_calls"] = calls
            self.messages.append(assistant)
            if not calls:
                return
            for call in calls:
                fn = call.get("function", {})
                name = fn.get("name", "unknown")
                args = parse_arguments(fn.get("arguments", {}))
                self.usage.tool_calls += 1
                yield AgentEvent("tool_start", f"{name} {args}")
                try:
                    result = await self.runner.execute(name, args)
                except (ToolError, TypeError) as exc:
                    result = f"Tool error: {exc}"
                self.messages.append({"role": "tool", "content": result})
                yield AgentEvent("tool_end", result)
        yield AgentEvent("error", "Stopped after the maximum number of tool rounds.")
