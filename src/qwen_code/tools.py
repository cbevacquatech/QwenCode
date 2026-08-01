from __future__ import annotations

import asyncio
import json
import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file in the workspace, optionally selecting a line range.",
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"}, "start_line": {"type": "integer", "minimum": 1},
                "end_line": {"type": "integer", "minimum": 1}}, "required": ["path"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List workspace files matching an optional glob pattern.",
            "parameters": {"type": "object", "properties": {
                "pattern": {"type": "string", "description": "Glob such as **/*.py"}}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search",
            "description": "Search text in workspace files using ripgrep.",
            "parameters": {"type": "object", "properties": {
                "query": {"type": "string"}, "glob": {"type": "string"}}, "required": ["query"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or completely replace a UTF-8 text file in the workspace.",
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_patch",
            "description": "Apply a unified patch with the system apply_patch utility.",
            "parameters": {"type": "object", "properties": {
                "patch": {"type": "string"}}, "required": ["patch"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a non-interactive shell command in the workspace. Risky commands require user approval.",
            "parameters": {"type": "object", "properties": {
                "command": {"type": "string"}, "timeout": {"type": "integer", "minimum": 1, "maximum": 120}},
                "required": ["command"]},
        },
    },
]


class ToolError(RuntimeError):
    pass


@dataclass(slots=True)
class ToolRunner:
    workspace: Path
    approve: Callable[[str], Awaitable[bool]]
    max_output: int = 30_000

    def _path(self, value: str) -> Path:
        path = (self.workspace / value).resolve() if not Path(value).is_absolute() else Path(value).resolve()
        try:
            path.relative_to(self.workspace)
        except ValueError as exc:
            raise ToolError(f"Path is outside workspace: {value}") from exc
        return path

    async def execute(self, name: str, args: dict[str, Any]) -> str:
        try:
            method = getattr(self, f"_tool_{name}")
        except AttributeError as exc:
            raise ToolError(f"Unknown tool: {name}") from exc
        try:
            result = await method(**args)
            return result[-self.max_output :]
        except (OSError, ValueError, asyncio.TimeoutError) as exc:
            raise ToolError(str(exc)) from exc

    async def _tool_read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        lines = self._path(path).read_text(encoding="utf-8").splitlines()
        chosen = lines[start_line - 1 : end_line]
        return "\n".join(f"{i}: {line}" for i, line in enumerate(chosen, start=start_line))

    async def _tool_list_files(self, pattern: str = "**/*") -> str:
        files = [str(p.relative_to(self.workspace)) for p in self.workspace.glob(pattern) if p.is_file()]
        return "\n".join(sorted(files)[:2000]) or "No files found."

    async def _tool_search(self, query: str, glob: str | None = None) -> str:
        cmd = ["rg", "--line-number", "--color", "never"]
        if glob:
            cmd += ["--glob", glob]
        cmd += ["--", query, "."]
        return await self._process(cmd, 30)

    async def _tool_write_file(self, path: str, content: str) -> str:
        target = self._path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Wrote {len(content.encode())} bytes to {target.relative_to(self.workspace)}"

    async def _tool_apply_patch(self, patch: str) -> str:
        proc = await asyncio.create_subprocess_exec(
            "git", "apply", "--whitespace=nowarn", "-", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, cwd=self.workspace,
        )
        output, _ = await proc.communicate(patch.encode())
        return output.decode(errors="replace") + f"\nexit code: {proc.returncode}"

    async def _tool_run_command(self, command: str, timeout: int = 60) -> str:
        if self._risky(command) and not await self.approve(command):
            return "User denied this command."
        return await self._process(["bash", "-lc", command], timeout)

    async def _process(self, cmd: list[str], timeout: int) -> str:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            cwd=self.workspace, env={**os.environ, "PAGER": "cat"},
        )
        try:
            output, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return f"Command timed out after {timeout}s."
        return output.decode(errors="replace") + f"\nexit code: {proc.returncode}"

    @staticmethod
    def _risky(command: str) -> bool:
        words = set(shlex.split(command, comments=True))
        dangerous = {"rm", "rmdir", "sudo", "su", "chmod", "chown", "mkfs", "shutdown", "reboot", "kill", "pkill"}
        network = {"curl", "wget", "ssh", "scp"}
        git_mutation = bool(words & {"push", "reset", "clean", "checkout"}) and "git" in words
        return bool(words & (dangerous | network)) or git_mutation


def parse_arguments(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return json.loads(value)
    return {}
