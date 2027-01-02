"""The open connector: only tools that read, whole books only when switched on, and limits."""
import asyncio
import os
import subprocess
import sys
import unittest

import public
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

LIBRARY_ONLY = ["read_passage", "search_library"]
TOOLS = "import asyncio, public\nprint(sorted(t.name for t in asyncio.run(public.server.list_tools())))"


def tools(setting: str) -> str:
    return subprocess.run([sys.executable, "-c", TOOLS], env=os.environ | {"PUBLIC_BOOKS": setting}, capture_output=True, text=True, check=True).stdout.strip()


class Open(unittest.TestCase):
    def test_whole_books_only_when_switched_on(self) -> None:
        self.assertEqual(tools(""), str(LIBRARY_ONLY))
        self.assertEqual(tools("on"), str(sorted([*LIBRARY_ONLY, "find_book", "grep_books", "read_page"])))

    def test_every_tool_only_reads(self) -> None:
        async def listed() -> list[bool]:
            async with Client(public.server) as client:
                return [bool(t.annotations and t.annotations.read_only_hint) for t in (await client.list_tools()).tools]

        self.assertTrue(all(asyncio.run(listed())))

    def test_the_board_is_not_part_of_it(self) -> None:
        loaded = subprocess.run([sys.executable, "-c", "import sys, public\nprint([m for m in ('board', 'access', 'app', 'connector') if m in sys.modules])"], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(loaded, "[]")

    def test_a_limit_a_minute(self) -> None:
        limit = public.Limit(2)
        limit.take()
        limit.take()
        with self.assertRaises(ToolError):
            limit.take()


if __name__ == "__main__":
    unittest.main()
