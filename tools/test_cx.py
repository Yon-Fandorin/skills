"""Offline screen fixtures and command tests for the cx companion."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


loader = importlib.machinery.SourceFileLoader("cx", str(Path(__file__).with_name("cx")))
spec = importlib.util.spec_from_loader(loader.name, loader)
cx = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cx
loader.exec_module(cx)


def collapsed(count=1, countdown=""):
    noun = "question" if count == 1 else "questions"
    return f"• Queued follow-up inputs\n  ? {count} {noun}{countdown}\n    ⇧← to answer\n"


EXPANDED = """
  1 of 2

  Which YAML field should be used?

› 1. name (Recommended)
  2. title
  3. Other

  enter submit   ⌃] skip   ⇧→ main prompt
  ⇧← next question
"""

SECOND = """
  2 of 2

  Should the value be required?

  1. Optional
› 2. Required
  3. Other

  enter submit   ⌃] skip   ⇧→ prev question
"""

APPROVAL = """
Would you like to run the following command?
  python3 check.py
› 1. Yes, proceed
  2. No, and tell Codex what to do differently
"""


class QuestionScreenTests(unittest.TestCase):
    def test_collapsed_singular_plural_and_arbitrary_counts(self):
        for count in (1, 2, 12, 217):
            with self.subTest(count=count):
                request = cx.question_request(collapsed(count))
                self.assertEqual(request.count, count)
                self.assertEqual(request.items, {})

    def test_countdown_does_not_change_request(self):
        self.assertEqual(cx.question_request(collapsed(2, " · 20s")),
                         cx.question_request(collapsed(2, " · 19s")))

    def test_ansi_and_borders(self):
        screen = "\n".join(f"│ \x1b[33m{line}\x1b[0m │" for line in collapsed(2).splitlines())
        self.assertEqual(cx.question_request(screen).count, 2)

    def test_remapped_answer_hint(self):
        self.assertIsNotNone(cx.question_request(collapsed().replace("⇧←", "F12")))

    def test_counts_and_queue_messages_alone_are_not_questions(self):
        for screen in ("? 1 question", "? 2 questions\n⇧← to answer",
                       "• Queued follow-up inputs\n↳ Follow up\n⇧← edit last queued message",
                       collapsed(0), "> " + collapsed().replace("\n", "\n> "),
                       "1 of 2\nA question with no input footer", APPROVAL):
            with self.subTest(screen=screen):
                self.assertIsNone(cx.question_request(screen))

    def test_expanded_body_and_choices(self):
        request = cx.question_request(EXPANDED)
        self.assertEqual(request.count, 2)
        self.assertEqual(request.items, {
            "1": "Which YAML field should be used?\n1. name (Recommended)\n2. title\n3. Other"
        })

    def test_all_visible_questions_are_extracted(self):
        request = cx.question_request(EXPANDED + SECOND)
        self.assertEqual(set(request.items), {"1", "2"})
        self.assertIn("2. Required", request.items["2"])

    def test_selected_choice_does_not_change_identity(self):
        moved = EXPANDED.replace("› 1.", "  1.").replace("  2. title", "› 2. title")
        self.assertEqual(cx.question_request(EXPANDED), cx.question_request(moved))

    def test_freeform_and_legacy_question_overlay(self):
        screen = "Question 1/1 (1 unanswered)\nWhat value?\nType your answer (optional)\nenter to submit answer | esc to interrupt"
        self.assertEqual(cx.question_request(screen).items, {"1": "What value?"})

    def test_question_text_containing_submit_is_preserved(self):
        screen = EXPANDED.replace("Which YAML field should be used?", "Should we submit the form?")
        self.assertIn("Should we submit the form?", cx.question_request(screen).items["1"])

    def test_single_async_question_has_no_progress_row(self):
        screen = EXPANDED.replace("  1 of 2\n", "").replace("  ⇧← next question\n", "")
        request = cx.question_request("• Previous assistant message\n\n" + screen)
        self.assertEqual(request.count, 1)
        self.assertTrue(request.items["1"].startswith("Which YAML field"))
        self.assertNotIn("Previous assistant", request.items["1"])

    def test_single_freeform_question(self):
        screen = "What value?\n\nType your answer\n\nenter submit   ⌃] skip   ⇧→ main prompt"
        self.assertEqual(cx.question_request(screen).items, {"1": "What value?"})

    def test_typed_freeform_answer_still_counts_as_pending(self):
        screen = "What value?\n\nUser is typing\n\nenter submit   ⌃] skip   ⇧→ main prompt"
        self.assertEqual(cx.question_request(screen), cx.QuestionRequest(1))

    def test_approval_detection_is_preserved(self):
        self.assertIn("python3 check.py", cx.approval_request(APPROVAL))
        self.assertIsNone(cx.approval_request(EXPANDED))


class FakeClock:
    def __init__(self):
        self.elapsed = 0.0

    def monotonic(self):
        return self.elapsed

    def time(self):
        return 1_800_000_000 + self.elapsed

    def iso(self):
        return datetime.fromtimestamp(self.time(), timezone.utc).isoformat()

    def sleep(self, seconds):
        self.elapsed += seconds
        if self.elapsed > 50:
            raise AssertionError("wait did not finish within the fixture timeline")


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.clock = FakeClock()
        self.screen = collapsed()
        self.approval_screen = ""
        self.session = cx.Session("test", "test", ("test",))
        for name, replacement in (("monotonic", self.clock.monotonic),
                                  ("time", self.clock.time), ("sleep", self.clock.sleep)):
            self.stack.enter_context(patch.object(cx.time, name, replacement))
        for name, replacement in (("current_session", lambda: self.session),
                                  ("state_path", lambda session, name: self.root / name),
                                  ("pane_alive", lambda meta, session: True),
                                  ("now_iso", self.clock.iso), ("tmux", self.capture)):
            self.stack.enter_context(patch.object(cx, name, replacement))
        self.make_state("dev")

    def capture(self, *args, **kwargs):
        # Any accidental process launch or input delivery fails the offline tests.
        self.assertEqual(args[0], "capture-pane")
        screen = self.approval_screen if "-S" in args else self.screen
        if callable(screen):
            screen = screen()
        return subprocess.CompletedProcess(args, 0, screen, "")

    def make_state(self, name):
        state = self.root / name
        with cx.metadata_file(state, create=True) as (handle, meta):
            meta.pane_id = "%1"
            meta.window_name = f"cx-{name}"
            meta.started_at = self.clock.iso()
            meta.next_task = 2
            meta.sent_at = {"001": self.clock.iso()}
            cx.save_metadata(handle, meta)
        return state

    def meta(self, name="dev"):
        with cx.metadata_file(self.root / name) as (_, meta):
            return meta

    def completion_at(self, seconds):
        def completion(*args):
            return ("done", self.clock.time()) if self.clock.elapsed >= seconds else None
        self.stack.enter_context(patch.object(cx, "find_completion_event", completion))

    def test_wait_reports_question_after_confirmation(self):
        events = cx.wait_for(["dev"], None, 10)
        self.assertEqual((events[0].code, events[0].message), (11, "질문 대기: cx-dev"))
        self.assertEqual(self.clock.elapsed, 2)

    def test_wait_outputs_every_visible_question_and_choice(self):
        self.screen = EXPANDED + SECOND
        event = cx.wait_for(["dev"], None, 10)[0]
        self.assertEqual(event.code, 11)
        self.assertIn("Which YAML field", event.message)
        self.assertIn("Should the value", event.message)
        self.assertIn("2. Required", event.message)

    def test_reported_question_pauses_timeout_across_wait_invocations(self):
        cx.wait_for(["dev"], None, 10)
        self.completion_at(12)
        event = cx.wait_for(["dev"], None, 0)[0]
        self.assertEqual(event.code, 0)
        self.assertGreaterEqual(self.clock.elapsed, 12)

    def test_growth_reports_again_but_same_set_does_not(self):
        cx.wait_for(["dev"], None, 10)
        self.screen = collapsed(2)
        event = cx.wait_for(["dev"], None, 10)[0]
        self.assertEqual(event.code, 11)
        self.assertEqual(sorted(q["count"] for q in self.meta().questions.values()), [1, 2])
        self.completion_at(12)
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 0)

    def test_growth_remains_paused_during_confirmation(self):
        cx.wait_for(["dev"], None, 10)
        self.screen = collapsed(2)
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 11)

    def test_count_can_drop_and_grow_again(self):
        for count in (1, 2, 1, 2):
            self.screen = collapsed(count)
            self.assertEqual(cx.wait_for(["dev"], None, 10)[0].code, 11)
        self.assertEqual(len(self.meta().questions), 4)

    def test_expansion_and_navigation_do_not_report_same_set_again(self):
        self.screen = collapsed(2)
        cx.wait_for(["dev"], None, 10)
        self.screen = lambda: EXPANDED if self.clock.elapsed < 8 else SECOND
        self.completion_at(12)
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 0)
        record = next(iter(self.meta().questions.values()))
        self.assertEqual(set(record["items"]), {"1", "2"})

    def test_changed_visible_question_with_same_count_reports_again(self):
        self.screen = EXPANDED.replace("1 of 2", "1 of 1")
        cx.wait_for(["dev"], None, 10)
        self.screen = self.screen.replace("Which YAML field should be used?", "Which key?")
        event = cx.wait_for(["dev"], None, 10)[0]
        self.assertEqual(event.code, 11)
        self.assertIn("Which key?", event.message)

    def test_disappearance_resumes_timeout(self):
        cx.wait_for(["dev"], None, 10)
        self.screen = lambda: collapsed() if self.clock.elapsed < 8 else "Working"
        with self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["dev"], None, 3)
        self.assertEqual(raised.exception.code, 124)
        self.assertGreaterEqual(self.clock.elapsed, 11)

    def test_transient_question_is_not_confirmed(self):
        self.screen = lambda: collapsed() if self.clock.elapsed < 2 else "Working"
        self.completion_at(4)
        self.assertEqual(cx.wait_for(["dev"], None, 10)[0].code, 0)
        self.assertEqual(self.meta().questions, {})

    def test_multi_target_wait_identifies_question_window(self):
        self.make_state("other")
        out = io.StringIO()
        with patch("sys.stdout", out):
            code = cx.wait(argparse.Namespace(names=["dev", "other"], timeout=10))
        self.assertEqual(code, 11)
        self.assertEqual(out.getvalue(), "[cx-dev]\n질문 대기: cx-dev\n")
        self.assertFalse(next(iter(self.meta("other").questions.values()))["reported"])

    def test_run_propagates_question_exit_code(self):
        with patch.object(cx, "send_task", return_value=1) as send, patch("sys.stdout", io.StringIO()) as out:
            code = cx.run(argparse.Namespace(name="dev", file="task.md", timeout=10))
        send.assert_called_once_with("dev", "task.md")
        self.assertEqual(code, 11)
        self.assertEqual(out.getvalue(), "질문 대기: cx-dev\n")

    def test_ls_reports_questions_without_acknowledging_them(self):
        with patch.object(cx, "windows", return_value=[("cx-dev", "@1", "%1", True)]), patch("sys.stdout", io.StringIO()) as out:
            cx.list_companions(argparse.Namespace(all=False))
        self.assertIn("질문 대기", out.getvalue())
        self.assertFalse(next(iter(self.meta().questions.values()))["reported"])
        self.assertEqual(cx.wait_for(["dev"], None, 10)[0].code, 11)

    def test_approval_exit_code_and_timeout_pause_are_preserved(self):
        self.screen = "Working"
        self.approval_screen = APPROVAL
        self.assertEqual(cx.wait_for(["dev"], None, 10)[0].code, 10)
        self.completion_at(12)
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 0)

    def test_dead_pane_returns_three(self):
        with patch.object(cx, "pane_alive", return_value=False), self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["dev"], None, 10)
        self.assertEqual(raised.exception.code, 3)

    def test_old_metadata_without_questions_is_readable(self):
        path = self.root / "dev" / "meta.json"
        data = json.loads(path.read_text())
        del data["questions"]
        del data["active_question"]
        path.write_text(json.dumps(data))
        self.assertEqual(self.meta().questions, {})

    def test_send_transmits_a_task_file_reference(self):
        with patch.object(cx, "tmux", return_value=subprocess.CompletedProcess([], 0, "", "")) as tmux, patch.object(cx, "read_task", return_value="Use name."):
            number = cx.send_task("dev", "answer.md")
        self.assertEqual(number, 2)
        args = tmux.call_args_list[0].args
        self.assertEqual(args[:5], ("send-keys", "-t", "%1", "-l", "--"))
        self.assertIn("[cx:002]", args[5])
        self.assertNotIn("Use name.", args[5])
        self.assertEqual((self.root / "dev" / "tasks" / "002.md").read_text(), "Use name.")
        self.assertEqual(tmux.call_args_list[-1].args, ("send-keys", "-t", "%1", "Enter"))


if __name__ == "__main__":
    unittest.main()
