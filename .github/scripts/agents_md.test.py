#!/usr/bin/env python3
# Tests for agents-md.sh. Run: python3 .github/scripts/agents_md.test.py
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "agents-md.sh"
ROOT, NESTED = "CLAUDE.md", ".claude/CLAUDE.md"


def run(files, repo="o/r"):
    with tempfile.TemporaryDirectory() as d:
        for name, text in files.items():
            p = Path(d, name)
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(text.encode())
        p = subprocess.run(["bash", str(SCRIPT)], cwd=d, capture_output=True, text=True,
                           env={**os.environ, "GITHUB_REPOSITORY": repo})
        return p.returncode, [l.split("::")[1] for l in p.stdout.splitlines() if l.startswith("::error")]


class AgentsMd(unittest.TestCase):
    def passes(self, files, **kw):
        self.assertEqual(run(files, **kw), (0, []))

    def fails(self, files, *where, **kw):
        self.assertEqual(run(files, **kw), (1, ["error file=" + w for w in where]))

    def test_passes(self):
        for name, files in {
            "neither file": {},
            "root import": {"AGENTS.md": "x\n", ROOT: "@AGENTS.md\n"},
            "no final newline": {"AGENTS.md": "x\n", ROOT: "@AGENTS.md"},
            "CRLF": {"AGENTS.md": "x\n", ROOT: "@AGENTS.md\r\n"},
            ".claude import": {"AGENTS.md": "x\n", NESTED: "@../AGENTS.md\n"},
        }.items():
            with self.subTest(name):
                self.passes(files)

    def test_fails(self):
        for name, files, where in [
            ("prose pointer", {"AGENTS.md": "x\n", ROOT: "See [AGENTS.md](AGENTS.md).\n"}, ROOT),
            ("import plus content", {"AGENTS.md": "x\n", ROOT: "@AGENTS.md\n\nmore\n"}, ROOT),
            ("content, no AGENTS.md", {ROOT: "# rules\n"}, ROOT),
            ("import of a missing file", {ROOT: "@AGENTS.md\n"}, ROOT),
            ("AGENTS.md alone", {"AGENTS.md": "x\n"}, "AGENTS.md"),
            ("wrong path from .claude", {"AGENTS.md": "x\n", NESTED: "@AGENTS.md\n"}, NESTED),
        ]:
            with self.subTest(name):
                self.fails(files, where)

    def test_the_user_level_file_is_exempt_in_its_own_repo_only(self):
        files = {"AGENTS.md": "x\n", ROOT: "# standing orders\n", NESTED: "@../AGENTS.md\n"}
        self.passes(files, repo="mark-brannan/claude")
        self.fails(files, ROOT)
        self.fails({**files, NESTED: "prose\n"}, NESTED, repo="mark-brannan/claude")


if __name__ == "__main__":
    unittest.main()
