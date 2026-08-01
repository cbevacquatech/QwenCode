from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    turns: int = 0
    tool_calls: int = 0
    elapsed_seconds: float = 0.0

    def add_generation(self, prompt: int, completion: int, elapsed: float) -> None:
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.elapsed_seconds += elapsed

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def tokens_per_second(self) -> float:
        return self.completion_tokens / self.elapsed_seconds if self.elapsed_seconds else 0.0

    def render(self) -> str:
        return (
            f"turns {self.turns}  tools {self.tool_calls}  "
            f"tokens {self.total_tokens:,} (in {self.prompt_tokens:,} / out {self.completion_tokens:,})  "
            f"{self.tokens_per_second:.1f} tok/s"
        )

