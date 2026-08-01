# Qwen Code

A local-first terminal coding agent powered by Ollama and `qwen3-coder:30b`. It provides a Codex/Claude Code-style chat interface, streams model output, lets the model inspect and edit a workspace, asks before risky shell commands, and tracks tokens, tool calls, turns, and generation speed.

## Setup

Requirements: Python 3.11+, [Ollama](https://ollama.com/), and `ripgrep` (`rg`).

```bash
ollama pull qwen3-coder:30b
python -m venv .venv
source .venv/bin/activate       # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e .
qwen-code /path/to/project
```

The default endpoint is `http://127.0.0.1:11434`. Configuration can be changed with flags or environment variables:

```bash
qwen-code . --model qwen3-coder:30b --host http://127.0.0.1:11434
QWEN_CODE_CONTEXT=65536 qwen-code .
```

## Controls

- Enter submits a prompt.
- `Ctrl+L` clears the display without erasing context.
- `Ctrl+R` resets conversation context and statistics.
- `Ctrl+C` exits.
- `/model NAME` changes model for subsequent requests.

The agent can read/list/search files, write files, apply patches, and run shell commands. Paths are confined to the selected workspace. Commands involving deletion, privileges, networking, destructive Git operations, or process control show an approval dialog.

## Notes

The 30B model needs substantial RAM/VRAM; Ollama may quantize or offload it depending on your hardware. Usage numbers come directly from Ollama's prompt/evaluation counters. Since this is fully local, there is no API token cost.
