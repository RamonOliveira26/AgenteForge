import re
import unittest
from pathlib import Path
from urllib.parse import urlparse

ADR = Path("docs/adr/001-system.md")
BODY = ADR.read_text(encoding="utf8")


class Architecture(unittest.TestCase):
    def test_links(self) -> None:
        links = re.findall(r"\]\(([^)]+)\)", BODY)
        self.assertGreaterEqual(len(links), 6)
        for link in links:
            if link.startswith("https://"):
                self.assertTrue(urlparse(link).hostname)
            else:
                self.assertTrue((ADR.parent / link).is_file())

    def test_lifecycle(self) -> None:
        diagrams = re.findall(r"~~~mermaid\n(.*?)~~~", BODY.replace(chr(96), "~"), re.DOTALL)
        self.assertEqual(len(diagrams), 3)
        edges = re.findall(r"(\S+) --> (\S+)", diagrams[-1])
        terminal = {"succeeded", "failed", "cancelled", "expired"}
        active = {"queued", "running", "waiting_approval", "retry_wait"}
        self.assertEqual({a for a, b in edges if b == "[*]"}, terminal)
        self.assertEqual({b for a, b in edges if a == "[*]"}, {"queued"})
        self.assertEqual({a for a, b in edges if b != "[*]"}, active | {"[*]"})
        self.assertEqual({b for a, b in edges}, terminal | active | {"[*]"})

    def test_matrix(self) -> None:
        rows = [line for line in BODY.splitlines() if line.startswith("| ")][1:]
        self.assertGreaterEqual(len(rows), 15)
        for row in rows:
            cells = row.split("|")[1:-1]
            self.assertEqual(len(cells), 5)
            self.assertTrue(all(c.strip() for c in cells))
