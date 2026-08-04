from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
from pathlib import Path

from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, Markdown, Static

from .agent import Agent
from .config import Config
from .ollama import OllamaClient
from .tools import ToolRunner


CSS = """
Screen { background: #101216; color: #d8dee9; }
Header { background: #171b22; color: #88c0d0; }
#main { height: 1fr; }
#chat-scroll { width: 1fr; border: solid #343b49; padding: 0 2; scrollbar-color: #4c566a; }
#chat { width: 1fr; height: auto; }
#side { width: 31; border: solid #343b49; padding: 1; background: #141820; }
.side-title { color: #88c0d0; text-style: bold; margin-top: 1; }
#status { color: #a3be8c; }
#usage { color: #b48ead; }
#input { dock: bottom; margin: 1 0 0 0; border: tall #5e81ac; }
#input:focus { border: tall #88c0d0; }
.approval { align: center middle; }
.approval-box { width: 72; height: auto; border: thick #d08770; background: #171b22; padding: 1 2; }
.approval-buttons { height: 3; align: right middle; }
.approval-buttons Button { margin-left: 1; }
"""


class ApprovalScreen(ModalScreen[bool]):
    def __init__(self, command: str) -> None:
        super().__init__()
        self.command = command

    def compose(self) -> ComposeResult:
        with Vertical(classes="approval-box"):
            yield Label("Approve command?", classes="side-title")
            yield Static(self.command)
            with Horizontal(classes="approval-buttons"):
                yield Button("Deny", id="deny")
                yield Button("Run", id="approve", variant="warning")

    @on(Button.Pressed)
    def choose(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "approve")


class QwenCodeApp(App[None]):
    CSS = CSS
    TITLE = "Qwen Code"
    SUB_TITLE = "local coding agent"
    BINDINGS = [("ctrl+l", "clear", "Clear"), ("ctrl+r", "reset", "Reset"), ("ctrl+c", "quit", "Quit")]

    def __init__(self, config: Config) -> None:
        super().__init__()
        self.config = config
        self.client = OllamaClient(config)
        self.runner = ToolRunner(config.workspace, self.approve)
        self.agent = Agent(config, self.client, self.runner)
        self.busy = False
        self.transcript = ""
        self._render_requested = asyncio.Event()
        self._render_task: asyncio.Task[None] | None = None
        self.chat = Markdown(id="chat")
        self.chat_scroll = VerticalScroll(self.chat, id="chat-scroll")
        self.status_widget = Static("connecting…", id="status")
        self.usage_widget = Static(self.agent.usage.render(), id="usage")
        self.input_widget = Input(placeholder="Ask Qwen to build, debug, or explain…", id="input")

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main"):
            yield self.chat_scroll
            with Vertical(id="side"):
                yield Label("MODEL", classes="side-title")
                yield Static(self.config.model)
                yield Label("WORKSPACE", classes="side-title")
                yield Static(str(self.config.workspace))
                yield Label("STATUS", classes="side-title")
                yield self.status_widget
                yield Label("USAGE", classes="side-title")
                yield self.usage_widget
                yield Label("COMMANDS", classes="side-title")
                yield Static("/help\n/clear\n/reset\n/model NAME\n/quit")
        yield self.input_widget
        yield Footer()

    async def on_mount(self) -> None:
        self._render_task = asyncio.create_task(self._render_chat())
        self.input_widget.focus()
        ok, message = await self.client.health()
        self.status_widget.update(message)
        if not ok:
            self.log_message(f"> **{message}**\n\nStart Ollama and run: `ollama pull {self.config.model}`")
        else:
            self.log_message("*Ready. Describe a coding task; Qwen can inspect and edit this workspace.*")

    async def on_unmount(self) -> None:
        if self._render_task is not None:
            self._render_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._render_task
        await self.client.close()

    async def _render_chat(self) -> None:
        """Render the newest transcript without queueing an update per token."""
        while True:
            await self._render_requested.wait()
            self._render_requested.clear()
            transcript = self.transcript
            await self.chat.update(transcript)
            if self.chat.is_mounted:
                self.chat_scroll.scroll_end(animate=False)

    def log_message(self, text: str) -> None:
        self.transcript += text
        if self.chat.is_mounted:
            self._render_requested.set()

    async def approve(self, command: str) -> bool:
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self.push_screen(ApprovalScreen(command), lambda result: future.set_result(bool(result)))
        return await future

    @on(Input.Submitted, "#input")
    def submitted(self, event: Input.Submitted) -> None:
        prompt = event.value.strip()
        if not prompt or self.busy:
            return
        event.input.clear()
        if prompt.startswith("/"):
            self.command(prompt)
        else:
            self.ask(prompt)

    def command(self, value: str) -> None:
        command, _, argument = value.partition(" ")
        if command == "/quit":
            self.exit()
        elif command == "/clear":
            self.action_clear()
        elif command == "/reset":
            self.action_reset()
        elif command == "/model" and argument:
            self.config.model = argument.strip()
            self.log_message(f"\n\n*Model changed to `{self.config.model}`.*")
        elif command == "/help":
            self.log_message("\n\n**Commands:** `/clear`, `/reset`, `/model NAME`, `/quit`")
        else:
            self.log_message(f"\n\n> Unknown command: `{value}`")

    @work(exclusive=True)
    async def ask(self, prompt: str) -> None:
        self.busy = True
        input_box = self.input_widget
        input_box.disabled = True
        self.status_widget.update("thinking…")
        self.log_message(f"\n\n## You\n\n{prompt}\n\n## Qwen\n\n")
        try:
            async for event in self.agent.run(prompt):
                if event.kind == "token":
                    self.log_message(event.text)
                elif event.kind == "tool_start":
                    self.log_message(f"\n\n> **Tool:** `{event.text}`\n\n")
                    self.status_widget.update("using tool…")
                elif event.kind == "tool_end":
                    preview = event.text.replace("\n", " ")[:180]
                    self.log_message(f"> {preview}\n\n")
                    self.status_widget.update("thinking…")
                elif event.kind == "error":
                    self.log_message(f"\n\n> **Error:** {event.text}")
                self.usage_widget.update(self.agent.usage.render())
        except Exception as exc:
            self.log_message(f"\n\n> **Request failed:** {exc}")
        finally:
            self.busy = False
            input_box.disabled = False
            input_box.focus()
            if self.status_widget.is_mounted:
                self.status_widget.update("ready")

    def action_clear(self) -> None:
        self.transcript = ""
        if self.chat.is_mounted:
            self._render_requested.set()

    def action_reset(self) -> None:
        self.agent.reset()
        self.action_clear()
        self.usage_widget.update(self.agent.usage.render())
        self.log_message("*Conversation and usage reset.*")


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Qwen3-Coder terminal agent")
    parser.add_argument("path", nargs="?", default=".", help="workspace directory")
    parser.add_argument("--model", help="Ollama model name")
    parser.add_argument("--host", help="Ollama host URL")
    args = parser.parse_args()
    config = Config.from_env()
    config.workspace = Path(args.path).resolve()
    if args.model:
        config.model = args.model
    if args.host:
        config.host = args.host.rstrip("/")
    if not config.workspace.is_dir():
        parser.error(f"not a directory: {config.workspace}")
    QwenCodeApp(config).run()


if __name__ == "__main__":
    main()
