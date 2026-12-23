#!/usr/bin/env python3
# Tests for followup_check.py. Run: python3 .github/scripts/followup_check.test.py
#
# What matters: a missed day heals, a reported one is not reported twice, and
# the checks end after the expiry; a later push is told from a first review;
# missing data is counted; a model's answer is checked before it is believed
# and inert once rendered; a failed call never reads as "nothing missed".
import contextlib
import datetime as dt
import importlib.util
import io
import json
import subprocess
import unittest
import zipfile
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("fc", Path(__file__).resolve().parent / "followup_check.py")
fc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fc)

D = dt.date
UNTIL = D(2026, 12, 30)


def row(what="claude-review", pr=1, ts="2026-12-24T10:00:00Z", model="claude-sonnet-5-5", cost=1.0, **kw):
    return {"what": what, "repo": "o/a", "pr": pr, "ts": ts, "model": model, "total_cost_usd": cost,
            "outcome": "success", "head_sha": "a" * 40, **kw}


def result(problems=(), **kw):
    return {"repo": "o/a", "pr": 1, "sha": "a" * 40, "problems": list(problems), "cut": False,
            "cost": 0.5, "error": None, **kw}


def problem(**kw):
    return {"path": "x.py", "line": 3, "problem": "Drops data.", "why": "Gone.", "security": False, **kw}


class Dates(unittest.TestCase):
    def test_before_the_first_date_nothing_is_due(self):
        self.assertIsNone(fc.due_check(D(2026, 12, 24), set(), UNTIL))

    def test_due_on_the_day_and_after_a_missed_day(self):
        for day in (25, 26, 28):
            self.assertEqual(fc.due_check(D(2026, 12, day), set(), UNTIL), (D(2026, 12, 25), False))

    def test_already_posted(self):
        self.assertIsNone(fc.due_check(D(2026, 12, 26), {D(2026, 12, 25)}, UNTIL))

    def test_only_the_latest_missed_date_is_handled(self):
        self.assertEqual(fc.due_check(D(2026, 12, 29), set(), UNTIL), (D(2026, 12, 29), True))
        self.assertIsNone(fc.due_check(D(2026, 12, 30), {D(2026, 12, 29)}, UNTIL))

    def test_ends_28_days_after_the_expiry(self):
        self.assertIsNotNone(fc.due_check(D(2027, 1, 27), set(), UNTIL))
        self.assertIsNone(fc.due_check(D(2027, 1, 28), set(), UNTIL))

    def test_repeats_every_28_days(self):
        self.assertEqual(fc.due_check(D(2027, 4, 6), set(), D(2027, 5, 1)), (D(2027, 4, 6), True))
        self.assertEqual(fc.schedule(D(2027, 4, 6))[1], (D(2027, 5, 4), True))

    def test_only_the_actions_bot_marks_a_date_done(self):
        body = "<!-- followup-check:2026-12-25 -->\nhi"
        got = fc.posted_dates([{"user": "someone", "body": body}, {"user": "github-actions[bot]", "body": None}])
        self.assertEqual(got, set())
        self.assertEqual(fc.posted_dates([{"user": "github-actions[bot]", "body": body}]), {D(2026, 12, 25)})

    def test_quality_reaches_back_to_the_last_one_reported(self):
        jan = D(2027, 1, 12)
        self.assertEqual(fc.quality_since(jan, {D(2026, 12, 25)}), fc.CHANGE)
        self.assertEqual(fc.quality_since(jan, {D(2026, 12, 29)}).date(), D(2026, 12, 29))

    def test_until(self):
        self.assertEqual(fc.read_until("env:\n  FOLLOWUP_SONNET_UNTIL: '2026-12-30'\n"), UNTIL)
        with self.assertRaises(fc.CheckError):
            fc.read_until("#   followup until FOLLOWUP_SONNET_UNTIL (in env)\n")

    def test_the_workflow_carries_the_date(self):
        self.assertIsInstance(fc.read_until(fc.WORKFLOW.read_text()), D)

    def test_nothing_due_reads_only_the_comments(self):
        with mock.patch.object(fc, "gh", return_value="") as gh, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fc.main(["due", "--date", "2026-12-24"]), 0)
        self.assertEqual(gh.call_count, 1)

    def test_a_failed_gather_is_red_and_posts_nothing(self):
        with mock.patch.object(fc, "gh", return_value="") as gh, \
                mock.patch.object(fc, "usage", side_effect=fc.CheckError("no")), \
                mock.patch.object(fc, "read_until", return_value=D(2999, 1, 1)), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(fc.main(["due", "--date", "2999-01-01"]), 1)
        self.assertEqual(gh.call_count, 1)


class Usage(unittest.TestCase):
    def test_later_push_by_tier_by_earlier_row_and_by_earlier_window(self):
        rows = [row(pr=1, ts="2026-12-24T12:00:00Z"), row(pr=1), row(pr=2, tier="followup"), row(pr=3), row(pr=4)]
        fc.mark_later(rows, [("o/a", 3)])
        self.assertEqual([r["later"] for r in rows], [True, False, True, True, False])

    def test_same_number_in_another_repo_is_another_pr(self):
        rows = [row(), row(ts="2026-12-24T12:00:00Z") | {"repo": "o/b"}]
        fc.mark_later(rows)
        self.assertEqual([r["later"] for r in rows], [False, False])

    def test_sums(self):
        rows = [row(cost=2.0, model="claude-fable-5-1", plan_used="40"), row(tier="followup", cost=0.5, plan_used="unknown"),
                row("claude-maxims", cost=0.25, plan_used="60"), row("claude-fixer", cost=0.125), row("claude-arete", cost=None)]
        fc.mark_later(rows)
        s = fc.summarize(rows, 3.5, missing=2)
        self.assertEqual((s["reviews"], s["later"], s["review_cost"], s["side_cost"], s["fable_cost"]),
                         (2, 1, 2.5, 0.25, 2.0))
        self.assertEqual((s["sonnet_later_mean"], s["plan_max"], s["plan_median"], s["no_cost"], s["missing"]),
                         (0.5, 60, 50, 1, 2))
        self.assertEqual(fc.rate(s, "reviews"), 4)

    def test_plan_used_absent_everywhere_is_not_recorded(self):
        self.assertIn("not recorded", "\n".join(fc.usage_table(fc.BASELINE, fc.BASELINE)))

    def test_an_unreadable_artifact_is_none_not_empty(self):
        a = {"repo": "o/a", "id": 1, "expired": False}
        with mock.patch.object(fc, "gh", return_value=b"no zip"), contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(fc.fetch(a))

    def test_a_forks_artifact_is_left_out_and_does_not_end_the_paging(self):
        page = [{"id": i, "created_at": "2026-12-24T00:00:00Z", "own": i != 5} for i in range(100)]
        with mock.patch.object(fc, "lines", side_effect=[page, page[:1]]):
            got = fc.artifacts("o/a", dt.datetime(2026, 12, 23, tzinfo=dt.timezone.utc))
        self.assertEqual((len(got), 5 in [a["id"] for a in got]), (100, False))

    def test_a_row_whose_pr_is_text_is_unreadable(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("h.jsonl", '{"pr": "1](x) @someone"}')
        with self.assertRaises(ValueError):
            fc.parse_rows(buf.getvalue(), "o/a")

    def test_rows_take_the_artifacts_repo(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("headless-run.jsonl", json.dumps({"repo": "evil/x", "pr": 1}) + "\n\n")
        self.assertEqual(fc.parse_rows(buf.getvalue(), "o/a"), [{"repo": "o/a", "pr": 1}])


class Quality(unittest.TestCase):
    def test_sample_order_repeats_and_spreads(self):
        items = [("a", i) for i in range(20)] + [("b", 1), ("c", 1)]
        one = fc.spread(items, lambda x: x[0], "2026-12-29")
        self.assertEqual(one, fc.spread(items, lambda x: x[0], "2026-12-29"))
        self.assertEqual({r for r, _ in one[:3]}, {"a", "b", "c"})
        self.assertEqual(sorted(one), sorted(items))

    def test_answers_that_are_believed(self):
        self.assertEqual(fc.parse_problems('```json\n{"problems": []}\n```'), [])
        got = fc.parse_problems(json.dumps({"problems": [problem()] * 5}), {"x.py"})
        self.assertEqual((len(got), got[0]["path"], got[0]["line"]), (3, "x.py", 3))
        got = fc.parse_problems(json.dumps({"problems": [problem(path="../etc", line=True)]}), {"x.py"})
        self.assertEqual((got[0]["path"], got[0]["line"]), (None, None))

    def test_answers_that_are_not(self):
        for bad in ("", "none found", "[]", "{}", '{"problems": "none"}', '{"problems": ["x"]}',
                    '{"problems": [{"problem": "x"}]}', '{"problems": [{"problem": "", "why": "y"}]}'):
            with self.assertRaises(ValueError, msg=bad):
                fc.parse_problems(bad)

    def test_rendered_text_is_inert(self):
        got = fc.plain("@mark <!-- followup-check:2027-01-12 --> [x](https://e.vil) #12 `a`\n# big\u202e")
        for live in ("@m", "<", "-->", "://", "#1", "\n", "\u202e"):
            self.assertNotIn(live, got)
        self.assertIn(r"\[x\]\(", got)
        self.assertEqual(fc.MARKER.findall(got), [])

    def audit(self, ask):
        with contextlib.redirect_stderr(io.StringIO()):
            return fc.audit(row(tier="followup"), "cli", ask, lambda r: ("{}", {"x.py"}, False))

    def test_a_failed_call_is_not_checked(self):
        def slow(*_):
            raise subprocess.TimeoutExpired("claude", 1)
        for ask in (slow, lambda *_: (None, 0.1), lambda *_: ("looks fine to me", 0.1)):
            res = self.audit(ask)
            self.assertIsNone(res["problems"])
            self.assertTrue(res["error"])
        self.assertEqual(self.audit(lambda *_: ('{"problems": []}', 0.1))["problems"], [])

    def test_all_failed_does_not_support_an_extension(self):
        for results in ([], [result(problems=()) | {"problems": None, "error": "timed out"}]):
            text, checked = fc.quality_lines(results)
            self.assertFalse(checked)
            self.assertIn("does not support an extension", text[0])

    def test_failures_are_named_beside_what_was_checked(self):
        text, checked = fc.quality_lines([result([problem()]), result(pr=9) | {"problems": None, "error": "x"}])
        text = "\n".join(text)
        self.assertTrue(checked)
        self.assertIn("re-read 1 push that", text)
        self.assertIn("Not checked, the call failed: [a#9]", text)
        self.assertIn(f"https://github.com/o/a/blob/{'a' * 40}/x.py#L3", text)

    def test_a_security_problem_is_not_described(self):
        text = "\n".join(fc.quality_lines([result([problem(security=True)])])[0])
        self.assertNotIn("Drops data", text)
        self.assertNotIn("x.py", text)


class Comment(unittest.TestCase):
    def body(self, date, results, until=UNTIL, days=7.0):
        return fc.render(date, date, until, fc.BASELINE, fc.BASELINE | {"days": days}, results, "2026-12-23T09:00:00Z")

    def test_shape(self):
        body = self.body(D(2026, 12, 29), [result()])
        self.assertEqual(fc.MARKER.findall(body), ["2026-12-29"])
        self.assertEqual(body.count("@"), 1)
        self.assertTrue(body.endswith("🤖 followup-review-check\n"))
        self.assertIn("`'2027-01-13'`", body)
        self.assertNotIn("does not support", body)

    def test_usage_only_day_asks_nothing(self):
        body = self.body(D(2026, 12, 25), None, days=2.0)
        self.assertIn("Nothing to do now", body)
        self.assertIn("2026-12-29", body)
        self.assertIn("2.0 days of data scaled to 7", body)

    def test_unchecked_quality_when_the_expiry_is_near(self):
        self.assertIn("Quality was not checked", self.body(D(2026, 12, 29), None))

    def test_after_the_expiry_it_says_so(self):
        body = self.body(D(2027, 1, 12), [result()])
        self.assertIn("switched off after 2026-12-30", body)
        self.assertIn("switch it back on", body)


if __name__ == "__main__":
    unittest.main()
