from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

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


if __name__ == "__main__":
    unittest.main()
