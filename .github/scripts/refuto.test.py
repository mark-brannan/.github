#!/usr/bin/env python3
# Tests for refuto.py. Run: python3 .github/scripts/refuto.test.py
#
# What matters: a theorem is a target when its declaration changed or it is new
# to comparator.json, and not when only another theorem, a comment, a docstring
# or a blank line changed; a change outside any theorem, or to a Lake setting,
# makes every listed theorem a target; a package below the root is read from its
# own directory; the comment says nothing to test, refuted, unfinished or not
# checked from the state the run step leaves, and always carries the marker,
# one per package, the workflow finds it by.
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "refuto.py"

LEAN = """import Mathlib

namespace Demo

def double (n : Nat) : Nat := n + n

-- a comment
theorem double_eq (n : Nat) : double n = 2 * n := by
  unfold double
  omega

theorem other : 1 + 1 = 2 := by
  rfl

end Demo
"""


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class Targets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "c")
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                              text=True, check=True).stdout.strip()

    def base(self, package="."):
        self.write(("" if package == "." else package + "/") + "Demo.lean", LEAN)
        return self.commit_package(package)

    def commit_package(self, package="."):
        pre = "" if package == "." else package + "/"
        self.write(pre + "lakefile.toml", 'name = "demo"\n')
        self.write(pre + "comparator.json",
                   json.dumps({"theorem_names": ["Demo.double_eq", "Demo.other"]}))
        return self.commit()

    def targets(self, base, package="."):
        self.commit()
        out = subprocess.run([sys.executable, TOOL, "targets", "--base", base, "--package", package],
                             cwd=self.root, capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_one_changed_proof(self):
        base = self.base()
        self.write("Demo.lean", LEAN.replace("  rfl", "  norm_num"))
        got = self.targets(base)
        self.assertEqual(got["targets"], ["Demo.other"])
        self.assertIn("Demo.lean", got["why"])

    def test_path_with_a_space_and_a_non_ascii_name(self):
        for path in ("Demo/Main Theorems.lean", "Démo.lean"):
            with self.subTest(path=path):
                self.write(path, LEAN)
                base = self.base()
                self.write(path, LEAN.replace("  rfl", "  norm_num"))
                got = self.targets(base)
                self.assertEqual(got["targets"], ["Demo.other"])
                self.assertIn(path, got["why"])
                self.write(path, LEAN)

    def test_changed_statement(self):
        base = self.base()
        self.write("Demo.lean", LEAN.replace("double n = 2 * n", "double n = n * 2"))
        self.assertEqual(self.targets(base)["targets"], ["Demo.double_eq"])

    def test_comment_and_blank_lines_only(self):
        base = self.base()
        self.write("Demo.lean", LEAN.replace("-- a comment", "-- another\n\n"))
        got = self.targets(base)
        self.assertEqual(got["targets"], [])
        self.assertEqual(got["why"], "no listed theorem changed")

    def test_docstrings_and_block_comments_only(self):
        for before, after in (
                ("/-- A docstring. -/", "/-- Another. -/"),
                ("/-- Two\nlines. -/", "/-- Two\n\nother lines. -/"),
                ("/- a /- nested -/ one -/", "/- a /- nested -/\ntheorem -/"),
                ("/-! Section -/", "")):
            with self.subTest(before=before, after=after):
                self.write("Demo.lean", LEAN.replace("-- a comment", before))
                base = self.commit_package()
                self.write("Demo.lean", LEAN.replace("-- a comment", after))
                self.assertEqual(self.targets(base)["targets"], [])

    def test_comment_beside_code_in_a_proof(self):
        self.write("Demo.lean", LEAN.replace("  rfl", "  rfl -- why"))
        base = self.commit_package()
        self.write("Demo.lean", LEAN.replace("  rfl", "  /- because -/ rfl"))
        self.assertEqual(self.targets(base)["targets"], [])

    def test_docstring_on_the_theorem_line(self):
        one = LEAN.replace("theorem other", "/-- doc -/ theorem other")
        self.write("Demo.lean", one)
        base = self.commit_package()
        self.write("Demo.lean", one.replace("  rfl", "  norm_num"))
        self.assertEqual(self.targets(base)["targets"], ["Demo.other"])

    def test_comment_marks_that_open_no_comment_hide_no_change(self):
        for code in ('"/-"', '"--"', "'\"' ++ \"/-\"", '"\\"/-"', "{x // x//-1 = x}"):
            with self.subTest(code=code):
                one = LEAN.replace("  rfl", f"  exact foo {code} rfl /- end -/")
                self.write("Demo.lean", one)
                base = self.commit_package()
                self.write("Demo.lean", one.replace(" rfl /-", " trivial /-"))
                self.assertEqual(self.targets(base)["targets"], ["Demo.other"])

    def test_definition_changes_every_theorem(self):
        base = self.base()
        self.write("Demo.lean", LEAN.replace(":= n + n", ":= 2 * n"))
        got = self.targets(base)
        self.assertEqual(got["targets"], ["Demo.double_eq", "Demo.other"])
        self.assertIn("outside a theorem", got["why"])

    def test_lake_setting_changes_every_theorem(self):
        base = self.base()
        self.write("lean-toolchain", "leanprover/lean4:v4.37.1\n")
        got = self.targets(base)
        self.assertEqual(got["targets"], ["Demo.double_eq", "Demo.other"])
        self.assertIn("lean-toolchain", got["why"])

    def test_new_to_comparator(self):
        base = self.base()
        self.write("Demo.lean", LEAN.replace("end Demo", "theorem fresh : True := trivial\n\nend Demo"))
        self.write("comparator.json",
                   json.dumps({"theorem_names": ["Demo.double_eq", "Demo.other", "Demo.fresh"]}))
        self.assertEqual(self.targets(base)["targets"], ["Demo.fresh"])

    def test_nothing_lean_changed(self):
        base = self.base()
        self.write("README.md", "hello\n")
        self.assertEqual(self.targets(base)["targets"], [])

    def test_package_below_root(self):
        base = self.base("pkg")
        self.write("pkg/Demo.lean", LEAN.replace("  rfl", "  norm_num"))
        self.write("Elsewhere.lean", "def x := 1\n")
        self.assertEqual(self.targets(base, "pkg")["targets"], ["Demo.other"])

    def test_package_written_with_dot_slash(self):
        base = self.base("pkg")
        self.write("pkg/lean-toolchain", "leanprover/lean4:v4.37.1\n")
        got = self.targets(base, "./pkg")
        self.assertEqual(got["targets"], ["Demo.double_eq", "Demo.other"])
        self.assertIn("lean-toolchain", got["why"])

    def test_same_short_name_in_two_namespaces(self):
        two = ("namespace A\ntheorem foo : True := trivial\nend A\n"
               "namespace B\ntheorem foo : True := trivial\nend B\n")
        self.write("Two.lean", two)
        self.write("comparator.json", json.dumps({"theorem_names": ["A.foo"]}))
        base = self.commit()
        self.write("Two.lean", two.replace("trivial", "by trivial", 1))
        self.assertEqual(self.targets(base)["targets"], ["A.foo"])

    def test_universe_polymorphic_theorem(self):
        one = "theorem u.{v} : True := trivial\n"
        self.write("U.lean", one)
        self.write("comparator.json", json.dumps({"theorem_names": ["u"]}))
        base = self.commit()
        self.write("U.lean", one.replace("trivial", "by trivial"))
        self.assertEqual(self.targets(base)["targets"], ["u"])

    def test_no_comparator(self):
        self.write("README.md", "x\n")
        base = self.commit()
        got = self.targets(base)
        self.assertEqual(got["targets"], [])
        self.assertIn("comparator.json", got["why"])


class Comment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def comment(self, targets=None, package=".", **files):
        if targets is not None:
            (self.state / "targets.json").write_text(json.dumps(targets))
        for name, text in files.items():
            (self.state / name).write_text(text)
        return subprocess.run([sys.executable, TOOL, "comment", "--state", self.state, "--targets",
                               self.state / "targets.json", "--run-url", "https://run", "--version", "0.1.0",
                               "--package", package],
                              capture_output=True, text=True, check=True).stdout

    def test_nothing_to_test(self):
        out = self.comment({"targets": [], "why": "no listed theorem changed"}, stage="none")
        self.assertTrue(out.startswith("<!-- refuto-report . -->\n"))
        self.assertIn("Nothing to test: no listed theorem changed.", out)
        self.assertIn("never blocks", out)

    def test_each_package_has_its_own_marker_and_heading(self):
        out = self.comment({"targets": [], "why": "w"}, package="pkg", stage="none")
        self.assertTrue(out.startswith("<!-- refuto-report pkg -->\n"))
        self.assertIn("this PR changes in `pkg`", out)

    def test_refuted(self):
        out = self.comment({"targets": ["A.b"], "why": "changed in A.lean"}, stage="search", exit="1",
                           output="A.b (open) [refuted]", seconds="200")
        self.assertIn("**Refuted.**", out)
        self.assertIn("`A.b`", out)
        self.assertIn("A.b (open) [refuted]", out)
        self.assertIn("200 s", out)

    def test_nothing_refuted(self):
        out = self.comment({"targets": ["A.b"], "why": "w"}, stage="search", exit="0")
        self.assertIn("Nothing refuted.", out)

    def test_unfinished(self):
        out = self.comment({"targets": ["A.b"], "why": "w"}, stage="build", exit="124")
        self.assertIn("**Unfinished.** Stopped at its 5-minute limit, during build", out)

    def test_setup_failed(self):
        out = self.comment({"targets": ["A.b"], "why": "w"}, stage="setup", exit="100", output="E: apt")
        self.assertIn("**Not checked.** setup failed (exit 100)", out)
        self.assertIn("E: apt", out)

    def test_targets_failed_no_file(self):
        out = self.comment(None, stage="targets", exit="1", output="Traceback")
        self.assertIn("**Not checked.** targets failed (exit 1)", out)

    def test_fences_in_output_cannot_close_the_block(self):
        out = self.comment({"targets": ["A.b"], "why": "w"}, stage="search", exit="2", output="a\n```\nb")
        self.assertEqual(out.count("```"), 2)


if __name__ == "__main__":
    unittest.main()
