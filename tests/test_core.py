from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

from qwen_code.app import QwenCodeApp
from qwen_code.config import Config
from qwen_code.stats import Usage
from qwen_code.tools import ToolError, ToolRunner


async def allow(_: str) -> bool:
    return True


class CoreTests(unittest.TestCase):
    def test_usage_render(self) -> None:
        usage = Usage(prompt_tokens=100, completion_tokens=50, turns=1, elapsed_seconds=2)
        self.assertEqual(usage.total_tokens, 150)
        self.assertIn("25.0 tok/s", usage.render())

    def test_path_is_confined(self) -> None:
        with TemporaryDirectory() as directory:
            runner = ToolRunner(Path(directory), allow)
            with self.assertRaises(ToolError):
                runner._path("../outside.txt")

    def test_risky_commands(self) -> None:
        self.assertTrue(ToolRunner._risky("rm -rf build"))
        self.assertTrue(ToolRunner._risky("git reset --hard"))
        self.assertFalse(ToolRunner._risky("pytest -q"))


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def test_markdown_render_task_is_drained_on_shutdown(self) -> None:
        app = QwenCodeApp(Config.from_env())
        app.client.health = AsyncMock(return_value=(True, "ready"))
        app.client.close = AsyncMock()

        async with app.run_test() as pilot:
            for _ in range(100):
                app.log_message("token ")
            await pilot.pause()
            self.assertIn("token", app.chat.source)

            app.action_clear()
            await pilot.pause()
            self.assertEqual(app.chat.source, "")

        app.client.close.assert_awaited_once()
        self.assertTrue(app._render_task is not None and app._render_task.done())


if __name__ == "__main__":
    unittest.main()
