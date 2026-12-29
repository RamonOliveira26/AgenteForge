import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tracking as t


class LedgerTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        t.git("init", "-q", "-b", "main")
        t.git("config", "user.name", "Fixture")
        t.git("config", "user.email", "fixture@example.invalid")
        t.git("config", "commit.gpgsign", "false")

    def commit(self, step: str) -> str:
        Path("sample").write_text(os.urandom(6).hex())
        t.git("add", "sample")
        t.git("commit", "-qm", "change", "-m", "AgentForge-Step: " + step)
        return t.git("rev-parse", "HEAD")

    def test_unborn_and_missing(self) -> None:
        self.assertEqual(t.history("EMPTY"), {})
        sha = self.commit("001")
        self.assertEqual(t.reconcile()["implementation"]["unrecorded"], ["001"])
        self.assertEqual(t.reconcile(True)["pending"], {"001": ["checks", "push"]})
        self.assertEqual(t.read(t.EVIDENCE / "001/receipt.json")["commit"], sha)

    def test_base_and_duplicate(self) -> None:
        base = self.commit("001")
        t.atomic(t.HOME / "base.json", {"base_sha": base})
        self.commit("001")
        self.assertEqual(len(t.history(base)["001"]), 1)
        self.commit("001")
        self.assertEqual(t.reconcile()["implementation"]["duplicate_steps"], ["001"])
        with self.assertRaises(ValueError):
            t.reconcile(True, "001")

    def test_orphan(self) -> None:
        path = t.EVIDENCE / "002/receipt.json"
        t.atomic(path, {"commit": "unknown", "pending": []})
        self.assertEqual(t.reconcile(True)["implementation"]["conflicts"], ["002"])
        self.assertEqual(t.read(path)["commit"], "unknown")

    def test_interrupted(self) -> None:
        path = t.HOME / "state.json"
        t.atomic(path, {"revision": 1})
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            t.atomic(path, {"revision": 2})
        self.assertEqual(t.read(path), {"revision": 1})

    def test_concurrent(self) -> None:
        command = [sys.executable, str(Path(t.__file__).with_name("af")), "status"]
        with t.lock():
            second = subprocess.run(command, check=False, capture_output=True)
            self.assertIn(b"lock", second.stderr)
            self.assertNotEqual(second.returncode, 0)
        self.assertEqual(subprocess.run(command, check=False, capture_output=True).returncode, 0)
