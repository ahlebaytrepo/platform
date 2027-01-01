"""What happens when the library is away: uv run by py.sh, without a server."""
import asyncio
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import library


class Broken(BaseHTTPRequestHandler):
    """A library that is reloading: an error page, or no answer at all."""

    wait = 0

    def do_POST(self) -> None:
        time.sleep(self.wait)
        self.send_response(502)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html>Bad gateway</html>")

    def log_message(self, *_: object) -> None:
        pass


class LibraryAway(unittest.TestCase):
    def away(self, address: str) -> None:
        with patch.object(library, "LIBRARY", address), patch.object(library, "SECONDS", 1), self.assertRaisesRegex(library.Unavailable, "The board works as before"):
            asyncio.run(library.ask("search", {"query": "a"}))

    def test_nobody_there(self) -> None:
        self.away("http://127.0.0.1:9/mcp")

    def test_an_error_page_and_a_long_wait(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), Broken)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        for wait in (0, 2):
            with self.subTest(wait=wait), patch.object(Broken, "wait", wait):
                self.away(f"http://127.0.0.1:{server.server_port}/mcp")


if __name__ == "__main__":
    unittest.main()
