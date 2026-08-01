from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class Config:
    model: str = "qwen3-coder:30b"
    host: str = "http://127.0.0.1:11434"
    workspace: Path = Path.cwd()
    context_window: int = 32_768
    temperature: float = 0.2
    max_tool_rounds: int = 12

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            model=os.getenv("QWEN_CODE_MODEL", "qwen3-coder:30b"),
            host=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/"),
            workspace=Path(os.getenv("QWEN_CODE_WORKSPACE", Path.cwd())).resolve(),
            context_window=int(os.getenv("QWEN_CODE_CONTEXT", "32768")),
            temperature=float(os.getenv("QWEN_CODE_TEMPERATURE", "0.2")),
        )

