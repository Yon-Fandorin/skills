"""Offline screen, notification and tmux tests for the cx companion."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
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


class CodexWindow:
    """Show a Codex input box that takes a paste and may read Enter as a line break."""

    def __init__(self, line_breaks=0, screen=None):
        self.line_breaks = line_breaks
        self.screen = screen
        self.text = ""
        self.submitted = []
        self.enters = 0

    def tmux(self, *args, check=True, input_text=None):
        output = ""
        if args[0] == "load-buffer":
            self.text += input_text
        elif args[0] == "capture-pane":
            output = self.screen or f"• Earlier answer\n\n› {self.text}\n\n  gpt fixture\n"
        elif args[0] == "send-keys" and args[-1] == "Enter":
            self.enters += 1
            if self.enters <= self.line_breaks:
                self.text += "\n  "
            else:
                self.submitted.append(self.text)
                self.text = ""
        else:
            raise AssertionError(args)
        return subprocess.CompletedProcess(args, 0, output, "")


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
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

    def make_state(self, name, app="codex"):
        state = self.root / name
        with cx.metadata_file(state, create=True) as (handle, meta):
            meta.pane_id = "%1"
            meta.window_name = f"cx-{name}"
            meta.app = app
            meta.started_at = self.clock.iso()
            meta.sent_at[f"{meta.next_task:03d}"] = self.clock.iso()
            meta.next_task += 1
            cx.save_metadata(handle, meta)
        return state

    def meta(self, name="dev"):
        with cx.metadata_file(self.root / name) as (_, meta):
            return meta

    def completion_at(self, seconds):
        def completion(*args):
            return ("done", self.clock.time()) if self.clock.elapsed >= seconds else None
        self.stack.enter_context(patch.object(cx, "find_completion_event", completion))

    def yo_notice(self, event, **fields):
        payload = {"version": 1, "session_id": "fixture", "turn": 1, "event": event, **fields}
        cx.notify_yo(self.root / "worker", self.meta("worker").started_at, payload)

    def send_yo(self, body):
        with (
            patch.object(cx, "tmux", return_value=subprocess.CompletedProcess([], 0)),
            patch("sys.stdin", io.StringIO(body)),
        ):
            number = cx.send_task("worker", None)
        return f"[cx:{number:03d}]\n{body}"

    def yo_status(self):
        state = self.root / "worker"
        turns = cx.read_turns(state / "turns.jsonl")
        return cx.task_status("worker", state, self.meta("worker"), turns, True)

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
        self.assertNotIn("app", data)
        self.assertEqual(self.meta().app, "codex")

    def test_new_state_is_private_without_changing_existing_directories(self):
        state = self.root / "dev"
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        state.chmod(0o750)
        self.make_state("dev")
        self.assertEqual(state.stat().st_mode & 0o777, 0o750)

    def test_send_transmits_a_task_file_reference(self):
        window = CodexWindow()
        with patch.object(cx, "tmux", window.tmux), patch.object(cx, "read_task", return_value="Use name."):
            number = cx.send_task("dev", "answer.md")
        self.assertEqual(number, 2)
        self.assertIn("[cx:002]", window.submitted[0])
        self.assertNotIn("Use name.", window.submitted[0])
        self.assertEqual((self.root / "dev" / "tasks" / "002.md").read_text(), "Use name.")
        self.assertEqual(window.enters, 1)

    def test_send_presses_enter_again_when_codex_inserts_a_line_break(self):
        window = CodexWindow(line_breaks=2)
        with patch.object(cx, "tmux", window.tmux), patch.object(cx, "read_task", return_value="task"):
            cx.send_task("dev", None)
        self.assertEqual(window.enters, 3)
        self.assertEqual(len(window.submitted), 1)

    def test_send_fails_while_the_task_stays_in_the_input_box(self):
        window = CodexWindow(line_breaks=9)
        with patch.object(cx, "tmux", window.tmux), patch.object(cx, "read_task", return_value="task"):
            with self.assertRaisesRegex(cx.CxError, "남아 있습니다") as raised:
                cx.send_task("dev", None)
        self.assertEqual(raised.exception.code, 3)
        self.assertEqual(window.submitted, [])

    def test_send_does_not_press_enter_before_the_task_is_visible(self):
        window = CodexWindow(screen=APPROVAL)
        with patch.object(cx, "tmux", window.tmux), patch.object(cx, "read_task", return_value="task"):
            with self.assertRaisesRegex(cx.CxError, "Enter를 누르지 않았습니다") as raised:
                cx.send_task("dev", None)
        self.assertEqual(raised.exception.code, 3)
        self.assertEqual(window.enters, 0)

    def test_the_input_box_is_told_apart_from_a_sent_message(self):
        sent = "› [cx:002] task\n\n• Working (1s • esc to interrupt)\n\n"
        for box, held in (("› Ask Codex to do anything\n", False), ("› long draft [cx:0\n  02] task\n", True)):
            result = subprocess.CompletedProcess([], 0, sent + box, "")
            with self.subTest(box=box), patch.object(cx, "tmux", return_value=result):
                self.assertEqual(cx.codex_input_holds("%1", "[cx:002]"), held)

    def test_yo_uses_notifications_even_when_screen_looks_like_codex(self):
        self.make_state("worker", "yo")
        self.approval_screen = APPROVAL
        with patch.object(cx, "tmux") as tmux, self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["worker"], None, 3)
        self.assertEqual(raised.exception.code, 124)
        tmux.assert_not_called()

    def test_yo_requests_pause_until_resumed_and_can_recur(self):
        self.make_state("worker", "yo")
        command = {"title": "Allow", "prompt": "check.sh", "choices": ["Run", "Cancel"]}
        self.yo_notice("approval-needed", questions=[command])
        with (
            patch.object(cx, "windows", return_value=[("cx-worker", "@1", "%1", True)]),
            patch.object(cx, "tmux") as tmux,
            patch("sys.stdout", io.StringIO()),
        ):
            cx.list_companions(argparse.Namespace(all=False))
            approval = cx.wait_for(["worker"], None, 0)[0]
            tmux.assert_not_called()
        self.assertEqual(approval.code, 10)
        for value in ("check.sh", "Run", "Cancel"):
            self.assertIn(value, approval.message)

        def resume(seconds):
            self.clock.sleep(seconds)
            if self.clock.elapsed == 6:
                self.yo_notice("turn-resumed")

        with patch.object(cx.time, "sleep", resume), self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["worker"], None, 2)
        self.assertEqual(raised.exception.code, 124)
        self.assertEqual(self.clock.elapsed, 8)
        self.yo_notice("approval-needed", questions=[command])
        self.assertEqual(cx.wait_for(["worker"], None, 0)[0].code, 10)

    def test_yo_refuses_tasks_while_a_request_is_open(self):
        state = self.make_state("worker", "yo")
        for event, code in (("question-needed", 11), ("approval-needed", 10)):
            self.yo_notice(event, questions=[])
            with patch.object(cx, "tmux") as tmux, self.assertRaises(cx.CxError) as raised:
                cx.send_task("worker", None)
            self.assertEqual(raised.exception.code, code)
            tmux.assert_not_called()
            self.assertEqual(self.meta("worker").next_task, 2)
            self.assertFalse((state / "tasks/002.md").exists())
            self.yo_notice("turn-resumed")
        self.send_yo("next")
        self.assertTrue((state / "tasks/002.md").exists())

    def test_yo_public_and_secret_questions_and_completion(self):
        self.make_state("worker", "yo")
        questions = [
            {"title": "Target", "prompt": "Where?", "choices": ["Here", "There"]},
            {"title": "Path", "prompt": "Which file?", "choices": []},
        ]
        self.yo_notice("question-needed", questions=questions, secret=True)
        event = cx.wait_for(["worker"], None, 0)[0]
        self.assertEqual(event.code, 11)
        for value in ("Target", "Where?", "Here", "There", "Which file?"):
            self.assertIn(value, event.message)
        self.clock.sleep(1)
        self.yo_notice("turn-resumed")
        self.yo_notice("question-needed", questions=[], secret=True)
        self.assertEqual(cx.wait_for(["worker"], None, 0)[0].code, 11)
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message=None,
                       background=0, automatic_reports=False)
        self.assertEqual(cx.wait_for(["worker"], None, 0)[0].code, 0)

    def test_yo_failure_and_disconnect_survive_pane_exit(self):
        for event in ("turn-failed", "turn-interrupted", "session-stopped"):
            with self.subTest(event=event):
                self.clock.sleep(1)
                self.make_state("worker", "yo")
                if event == "session-stopped":
                    self.yo_notice(event, turn=None, session_id=None, reason="start_failed")
                    detail = "start_failed"
                else:
                    number = self.meta("worker").next_task - 1
                    self.yo_notice(event, inputs=[f"[cx:{number:03d}]\nbody"],
                                   last_message="partial", background=1, automatic_reports=True)
                    detail = "partial"
                with patch.object(cx, "pane_alive", return_value=False):
                    result = cx.wait_for(["worker"], None, 0)[0]
                self.assertEqual(result.code, 4)
                self.assertIn(detail, result.message)

    def test_yo_failure_has_reason_and_reply_and_a_held_input_has_its_own_result(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-failed", inputs=["[cx:001]\nfirst"], reason="usage_limit",
                       last_message="partial", background=0, automatic_reports=False)
        held = self.send_yo("held")
        self.yo_notice("input-rejected", turn=None, inputs=[held], reason="unavailable")
        failure = cx.wait_for(["worker"], 1, 0)[0]
        self.assertEqual(failure.code, 4)
        self.assertIn("usage_limit", failure.message)
        self.assertIn("partial", failure.message)
        rejected = cx.wait_for(["worker"], 2, 0)[0]
        self.assertEqual(rejected.code, 4)
        self.assertIn("unavailable", rejected.message)
        self.assertEqual(self.yo_status(), cx.YO_FAILURES["input-rejected"])

    def test_yo_rejected_input_can_finish_after_another_turn_ends(self):
        self.make_state("worker", "yo")
        second = self.send_yo("second")
        self.yo_notice("input-rejected", turn=None, inputs=[second], reason="interrupted")
        self.yo_notice("turn-interrupted", inputs=["[cx:001]\nfirst"])
        self.assertEqual(cx.wait_for(["worker"], 2, 0)[0].code, 4)

        self.yo_notice("turn-finished", turn=2, inputs=[second], last_message="done")
        result = cx.wait_for(["worker"], 2, 0)[0]
        self.assertEqual((result.code, result.message), (0, "done"))
        self.assertNotEqual(self.yo_status(), cx.YO_FAILURES["input-rejected"])

    def test_yo_merged_inputs_share_one_reply_without_shifting_the_next_task(self):
        state = self.make_state("worker", "yo")
        second = self.send_yo("second")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst", second],
                       last_message="shared", background=0, automatic_reports=False)
        third = self.send_yo("third")
        self.yo_notice("turn-finished", turn=2, inputs=[third], last_message="last",
                       background=0, automatic_reports=False)
        for number, reply in ((1, "shared"), (2, "shared"), (3, "last")):
            result = cx.wait_for(["worker"], number, 0)[0]
            self.assertEqual((result.code, result.message), (0, reply))
        turns = cx.read_turns(state / "turns.jsonl")
        self.assertEqual(len(turns), 2)
        self.assertNotIn("tasks", turns[0])

    def test_yo_manual_and_automatic_turns_cannot_finish_a_pending_task(self):
        self.make_state("worker", "yo")
        for inputs in (["manual\n[cx:001]"], []):
            self.yo_notice("turn-finished", inputs=inputs, last_message="other",
                           background=0, automatic_reports=False)
            with self.assertRaises(cx.CxError) as raised:
                cx.wait_for(["worker"], 1, 0)
            self.assertEqual(raised.exception.code, 124)

        self.yo_notice("turn-finished", turn=3, inputs=["[cx:001]\nfirst"],
                       last_message="right", background=0, automatic_reports=False)
        self.assertEqual(cx.wait_for(["worker"], 1, 0)[0].message, "right")

    def test_yo_matches_a_task_after_a_draft_only_with_its_saved_body(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="first")
        idle = self.yo_status()
        task = self.send_yo("second\nline  \n")
        self.yo_notice("turn-finished", inputs=["quote [cx:002]\nother"], last_message="other")
        self.assertNotEqual(self.yo_status(), idle)
        self.yo_notice("turn-finished", inputs=["draft " + task.rstrip()], last_message="right")
        self.yo_notice("turn-finished", inputs=["quote " + task + "more"], last_message="later")
        self.assertEqual(cx.wait_for(["worker"], 2, 0)[0].message, "right")
        self.assertEqual(self.yo_status(), idle)

    def test_yo_background_without_automatic_reports_finishes_immediately(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="done",
                       background=1, automatic_reports=False)
        result = cx.wait_for(["worker"], None, 0)[0]
        self.assertEqual((result.code, result.message), (0, "done"))
        self.assertEqual(self.clock.elapsed, 0)

    def test_yo_background_yields_to_a_follow_up_turn(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="early",
                       background=1, automatic_reports=True)

        def follow_up(seconds):
            self.clock.sleep(seconds)
            if self.clock.elapsed == 4:
                self.yo_notice("turn-finished", turn=2, inputs=[], last_message="final",
                               background=0, automatic_reports=True)

        with patch.object(cx.time, "sleep", follow_up):
            result = cx.wait_for(["worker"], None, 15)[0]
        self.assertEqual((result.code, result.message), (0, "final"))
        self.assertEqual(self.clock.elapsed, 4)

    def test_yo_background_grace_counts_from_notification_and_respects_timeout(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="running",
                       background=2, automatic_reports=True)
        with self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["worker"], None, 2)
        self.assertEqual(raised.exception.code, 124)
        result = cx.wait_for(["worker"], None, 30)[0]
        self.assertEqual(result.code, 0)
        self.assertIn("running", result.message)
        self.assertEqual(self.clock.elapsed, cx.YO_BACKGROUND_GRACE_SECONDS)
        self.yo_notice("turn-finished", turn=2, inputs=[], last_message="late",
                       background=0, automatic_reports=True)
        self.assertIn("running", cx.wait_for(["worker"], 1, 0)[0].message)

    def test_yo_disconnect_or_pane_exit_ends_grace_with_the_recorded_answer(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="done",
                       background=1, automatic_reports=True)
        with patch.object(cx, "pane_alive", return_value=False):
            result = cx.wait_for(["worker"], None, 0)[0]
            self.assertEqual((result.code, result.message), (0, "done"))
        self.yo_notice("session-stopped", reason="offline")
        result = cx.wait_for(["worker"], None, 0)[0]
        self.assertEqual((result.code, result.message), (0, "done"))
        self.yo_notice("session-resumed")
        self.assertEqual(cx.wait_for(["worker"], None, 0)[0].message, "done")
        self.assertEqual(self.clock.elapsed, 0)

    def test_yo_new_user_turn_ends_the_previous_grace_period(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="running",
                       background=1, automatic_reports=True)
        second = self.send_yo("next")
        self.yo_notice("turn-finished", turn=2, inputs=[second], last_message="other",
                       background=0, automatic_reports=True)
        self.assertEqual(cx.wait_for(["worker"], 1, 0)[0].message, "running")
        self.assertEqual(cx.wait_for(["worker"], 2, 0)[0].message, "other")

    def test_yo_automatic_turn_in_another_conversation_cannot_replace_a_reply(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="original",
                       background=1, automatic_reports=True)
        self.yo_notice("turn-finished", session_id="other", inputs=[], last_message="unrelated",
                       background=0, automatic_reports=True)
        self.assertEqual(cx.wait_for(["worker"], 1, 0)[0].message, "original")

    def test_yo_background_does_not_consume_an_explicit_follow_up(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="running",
                       background=1, automatic_reports=True)
        second = self.send_yo("follow up")
        self.yo_notice("turn-finished", turn=2, inputs=[], last_message="automatic",
                       background=0, automatic_reports=True)
        self.assertEqual(cx.wait_for(["worker"], 1, 0)[0].message, "automatic")
        with self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["worker"], 2, 0)
        self.assertEqual(raised.exception.code, 124)
        self.yo_notice("turn-finished", turn=3, inputs=[second], last_message="next",
                       background=0, automatic_reports=True)
        self.assertEqual(cx.wait_for(["worker"], None, 0)[0].message, "next")

    def test_yo_disconnect_ends_all_pending_waits(self):
        state = self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="done",
                       background=0, automatic_reports=False)
        with cx.metadata_file(state, write=True) as (handle, meta):
            meta.sent_at.update({"002": self.clock.iso(), "003": self.clock.iso()})
            meta.next_task = 4
            cx.save_metadata(handle, meta)
        self.yo_notice("session-stopped", turn=2, reason="offline")
        self.assertEqual(cx.wait_for(["worker"], 1, 0)[0].message, "done")
        for number in (2, 3):
            self.assertEqual(cx.wait_for(["worker"], number, 0)[0].code, 4)

    def test_yo_offline_applies_to_new_tasks_until_the_session_resumes(self):
        self.make_state("worker", "yo")
        self.yo_notice("turn-finished", inputs=["[cx:001]\nfirst"], last_message="done",
                       background=0, automatic_reports=False)
        idle = self.yo_status()
        self.yo_notice("session-stopped", turn=None, reason="offline")
        self.assertEqual(self.yo_status(), cx.YO_FAILURES["session-stopped"])
        second = self.send_yo("second")
        result = cx.wait_for(["worker"], None, 0)[0]
        self.assertEqual(result.code, 4)
        self.assertIn("offline", result.message)
        self.yo_notice("session-resumed", turn=None)
        self.assertNotEqual(self.yo_status(), cx.YO_FAILURES["session-stopped"])
        third = self.send_yo("third")
        self.yo_notice("turn-finished", turn=2, inputs=[second], last_message="back",
                       background=0, automatic_reports=False)
        self.assertEqual(cx.wait_for(["worker"], 2, 0)[0].message, "back")
        with self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["worker"], 3, 0)
        self.assertEqual(raised.exception.code, 124)
        self.yo_notice("turn-finished", turn=3, inputs=[third], last_message="last",
                       background=0, automatic_reports=False)
        self.assertEqual(cx.wait_for(["worker"], 3, 0)[0].message, "last")
        self.assertEqual(self.yo_status(), idle)

    def test_yo_resuming_another_conversation_keeps_the_previous_task_stopped(self):
        self.make_state("worker", "yo")
        self.clock.sleep(1)
        self.yo_notice("session-stopped", reason="offline")
        self.yo_notice("session-resumed", session_id="other", turn=None)
        self.assertEqual(cx.wait_for(["worker"], 1, 0)[0].code, 4)

        self.send_yo("next")
        with self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["worker"], 2, 0)
        self.assertEqual(raised.exception.code, 124)

    def test_yo_ignores_an_old_window_and_matches_out_of_order_results(self):
        state = self.make_state("worker", "yo")
        old_start = self.meta("worker").started_at
        self.clock.sleep(1)
        with cx.metadata_file(state, write=True) as (handle, meta):
            meta.started_at = self.clock.iso()
            meta.sent_at.update({"002": self.clock.iso(), "003": self.clock.iso()})
            meta.next_task = 4
            cx.save_metadata(handle, meta)
        cx.notify_yo(state, old_start, {"event": "session-stopped"})
        self.assertFalse(cx.read_turns(state / "turns.jsonl"))
        self.yo_notice("turn-failed", turn=2, inputs=["[cx:003]\nsecond"], last_message="second",
                       background=0, automatic_reports=False)
        self.yo_notice("turn-finished", inputs=["[cx:002]\nfirst"], last_message="first",
                       background=0, automatic_reports=False)
        self.assertEqual(cx.wait_for(["worker"], 2, 0)[0].message, "first")
        self.assertEqual(cx.wait_for(["dev", "worker"], None, 0)[0].code, 4)

    def test_yo_rejects_tier_before_starting_a_pane(self):
        with patch("sys.stderr", io.StringIO()), patch.object(cx, "tmux") as tmux:
            self.assertEqual(cx.main(["start", "worker", "--app", "yo", "--tier", "fast"]), 2)
        tmux.assert_not_called()

    def test_prune_removes_only_closed_yo_windows_with_a_finished_owner(self):
        state = self.make_state("worker", "yo")
        with (
            patch.object(cx, "session_state_path", return_value=self.root),
            patch.object(cx, "owner_status", return_value="끝남"),
            patch.object(cx, "windows", return_value=[("cx-worker", "@1", "%1", True)]) as windows,
            patch("sys.stdout", io.StringIO()),
        ):
            self.assertEqual(cx.main(["prune", "--yes"]), 0)
            self.assertTrue(state.exists())
            windows.return_value = []
            self.assertEqual(cx.main(["prune"]), 0)
            self.assertTrue(state.exists())
            self.assertEqual(cx.main(["prune", "--yes"]), 0)
            self.assertFalse(state.exists())


FAKE_APP = r'''
import json
from pathlib import Path
import subprocess
import sys
import tomllib
import tty

args = sys.argv[1:]
app = Path(sys.argv[0]).name
Path(app + ".json").write_text(json.dumps(args))

def report(prompt):
    if app == "yo":
        command = args[args.index("--notify-command") + 1]
        marker = prompt.splitlines()[0]
        print(marker, flush=True)
        with Path("inputs.jsonl").open("a") as handle:
            print(json.dumps(prompt), file=handle)
        event = {"event": "turn-finished", "inputs": [prompt], "last_message": marker,
                 "background": 0, "automatic_reports": False}
        subprocess.run(["sh", "-c", command], input=json.dumps(event) + "\n", text=True, check=True)
    else:
        command = tomllib.loads(args[1])["notify"]
        event = {"type": "agent-turn-complete", "client": "codex-tui", "thread-id": "fixture",
                 "input-messages": [prompt], "last-assistant-message": prompt}
        subprocess.run([*command, json.dumps(event)], check=True)

tty.setraw(sys.stdin.fileno())
print("\x1b[?2004h", end="", flush=True)
if app == "codex":
    report(args[-1])
    print("\r\n› ", end="", flush=True)
elif "--prompt" in args:
    report(args[args.index("--prompt") + 1])
while True:
    paste = bytearray()
    while (char := sys.stdin.buffer.read(1)) != b"\r":
        if not char:
            sys.exit()
        paste.extend(char)
        if app == "codex" and paste.endswith(b"\x1b[201~"):
            print(paste[6:-6].decode(), end="", flush=True)
    assert paste.startswith(b"\x1b[200~") and paste.endswith(b"\x1b[201~")
    if app == "codex":
        print("\r\n› ", end="", flush=True)
    report(paste[6:-6].decode())
'''


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class TmuxTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="cx-test-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.work = self.root / "work dir"
        self.work.mkdir()
        binary = self.root / "bin"
        binary.mkdir()
        for app in ("codex", "yo"):
            stub = binary / app
            stub.write_text(f"#!{sys.executable}\n{FAKE_APP}")
            stub.chmod(0o700)

        tmux = shutil.which("tmux")
        (binary / "tmux").symlink_to(tmux)
        self.env = {
            "HOME": str(self.root), "SHELL": "/bin/sh", "PATH": f"{binary}:/usr/bin:/bin",
            "LANG": "en_US.UTF-8", "XDG_STATE_HOME": str(self.root / "state"),
            "TMUX_TMPDIR": str(self.root),
        }
        server = [tmux, "-L", self.root.name, "-f", "/dev/null"]
        subprocess.run([*server, "new-session", "-d", "-s", "fixture", "/bin/sleep 120"],
                       env=self.env, check=True)
        self.addCleanup(subprocess.run, [*server, "kill-server"], env=self.env, check=True)
        subprocess.run([*server, "set-option", "-g", "default-shell", "/bin/sh"],
                       env=self.env, check=True)
        identity = subprocess.check_output([
            *server, "display-message", "-p", "-t", "fixture", "#{socket_path}\t#{pid}\t#{pane_id}",
        ], env=self.env, text=True)
        socket, pid, pane = identity.strip().split("\t")
        self.env = dict(self.env, TMUX=f"{socket},{pid},0", TMUX_PANE=pane)

    def invoke(self, *args, contents=None):
        result = subprocess.run(
            [sys.executable, str(Path(cx.__file__).resolve()), *args],
            env=self.env, input=contents, text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_immediate_exit_preserves_the_error_without_changing_the_origin_pane(self):
        (self.root / "bin/yo").write_text("#!/bin/sh\necho startup-error\nexit 2\n")
        self.invoke("start", "worker.1", "--app", "yo", "--cd", str(self.work))
        panes = subprocess.check_output(
            ["tmux", "list-panes", "-a", "-F", "#{pane_id} #{window_name} #{remain-on-exit}"],
            env=self.env, text=True,
        ).splitlines()
        retained = [line.split() for line in panes if line.endswith(" on")]
        self.assertEqual([row[1] for row in retained], ["cx-worker.1"])
        pane_id = retained[0][0]
        deadline = time.monotonic() + 5
        while subprocess.check_output(
            ["tmux", "display-message", "-p", "-t", pane_id, "#{pane_dead}"],
            env=self.env, text=True,
        ).strip() != "1":
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.assertIn("startup-error", self.invoke("peek", "worker.1"))

    def test_yo_and_default_codex_share_window_commands_and_keep_reports(self):
        state = self.root / "state/cx/fixture/worker"
        start = ["start", "worker", "--cd", str(self.work), "--task", "-"]
        extra = ["--fullscreen", "--add-dir", "two 'words' $here"]
        first = "첫 줄\n\n" + "  '본문' $value\n" * 1500
        follow_up = "두 번째\n\t마지막 줄 @src/main"
        subprocess.run(["tmux", "set-buffer", "-b", "keep", "sample"], env=self.env, check=True)
        self.invoke(*start, "--app", "yo", "--model", "host:fixture", "--effort", "low",
                    "--", *extra, contents=first)
        self.assertIn("[cx:001]", self.invoke("wait", "worker", "--timeout", "10"))
        args = json.loads((self.work / "yo.json").read_text())
        self.assertEqual(args[args.index("--model") + 1], "host:fixture")
        self.assertEqual(args[args.index("--effort") + 1], "low")
        self.assertEqual(args[args.index("--fullscreen"):args.index("--prompt")], extra)
        self.assertEqual(args[args.index("--prompt") + 1], f"[cx:001]\n{first}")
        self.assertEqual((state / "tasks/001.md").read_text(), first)
        report = self.invoke("run", "worker", "--timeout", "10", contents=follow_up)
        self.assertIn("[cx:002]", report)
        self.assertEqual((state / "tasks/002.md").read_text(), follow_up)
        inputs = (self.work / "inputs.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(line) for line in inputs],
                         [f"[cx:001]\n{first}", f"[cx:002]\n{follow_up}\n"])
        buffers = subprocess.check_output(
            ["tmux", "list-buffers", "-F", "#{buffer_name} #{buffer_full}"], env=self.env, text=True,
        )
        self.assertEqual(buffers.splitlines(), ["keep sample"])
        self.assertIn("[cx:002]", self.invoke("peek", "worker"))
        self.assertEqual(self.invoke("ls").split()[2:4], ["2", "2"])
        self.invoke("stop", "worker")
        self.assertTrue(state.exists())

        self.invoke(*start, "--tier", "fast", "--", "--no-alt-screen", contents="last")
        self.assertIn("[cx:003]", self.invoke("wait", "worker", "--timeout", "10"))
        self.assertIn("[cx:001]", self.invoke("wait", "worker", "001", "--timeout", "0"))
        args = json.loads((self.work / "codex.json").read_text())
        self.assertIn('service_tier="fast"', args)
        self.assertEqual(args[-2], "--no-alt-screen")
        self.assertIn("[cx:004]", self.invoke("run", "worker", "--timeout", "10", contents="next"))
        self.invoke("stop", "worker", "--purge")
        self.assertFalse(state.exists())


if __name__ == "__main__":
    unittest.main()
