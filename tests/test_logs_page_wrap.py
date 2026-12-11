"""The Logs page must wrap long lines so the '| path:' suffix stays visible."""
import re
import unittest
from pathlib import Path

LOGS_HTML = Path(__file__).resolve().parents[1] / "templates" / "logs.html"


class LogsPageWrapTests(unittest.TestCase):
    def test_log_pre_wraps_long_lines(self):
        html = LOGS_HTML.read_text(encoding="utf-8")
        match = re.search(r'<pre id="logContent"[^>]*>', html)
        self.assertIsNotNone(match, "logContent <pre> not found")
        tag = match.group(0)
        self.assertIn("white-space: pre-wrap", tag)
        self.assertIn("overflow-wrap: anywhere", tag)


if __name__ == "__main__":
    unittest.main()