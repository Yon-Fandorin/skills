"""Exercise cx with temporary records and an isolated tmux server, without a model."""

import argparse
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timezone
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "cx"
LOADER = importlib.machinery.SourceFileLoader("cx_under_test", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
cx = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cx
LOADER.exec_module(cx)


class RecordTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="cx-records-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        environment = patch.dict(os.environ, XDG_STATE_HOME=str(self.root))
        environment.start()
        self.addCleanup(environment.stop)
        self.session = cx.Session("test", "test", ("test",), "/tmp/cx-test.sock")
        questions = patch.object(cx, "observe_question", return_value=("", False))
        questions.start()
        self.addCleanup(questions.stop)
        blocks = patch.object(cx, "observe_block", return_value=False)
        blocks.start()
        self.addCleanup(blocks.stop)

    def state(self, name, owner=None):
        state = cx.state_path(self.session, name)
        with cx.metadata_file(state, create=True) as (handle, meta):
            meta.pane_id = "%42"
            meta.window_name = f"cx-{name}"
            meta.owner = owner or {}
            cx.save_metadata(handle, meta)
        return state

    def turn(self, path, *, message="finished", received_at=None, **payload):
        event = {
            "received_at": received_at or cx.now_iso(),
            "payload": {
                "type": "agent-turn-complete", "client": "codex-tui",
                "thread-id": "expected", "last-assistant-message": message,
                "input-messages": ["[cx:001] task"], **payload,
            },
        }
        with path.open("a") as handle:
            handle.write(json.dumps(event) + "\n")

    def test_completion_requires_matching_task_client_and_thread(self):
        path = self.root / "turns.jsonl"
        path.write_text("broken json\n[]\n")
        self.turn(path, **{"client": "other"})
        self.turn(path, **{"input-messages": ["[cx:002] other task"]})
        self.turn(path, **{"thread-id": "other"})
        meta = cx.Metadata(thread_id="expected")
        self.assertIsNone(cx.find_completion(path, 1, 0, meta))
        self.turn(path, message="matching report")
        self.assertEqual(cx.find_completion(path, 1, 0, meta), "matching report")

    def test_first_completion_remembers_thread(self):
        path = self.root / "turns.jsonl"
        self.turn(path)
        meta = cx.Metadata()
        self.assertEqual(cx.find_completion(path, 1, 0, meta), "finished")
        self.assertEqual(meta.thread_id, "expected")

    def test_legacy_completion_rejects_stale_events_and_title_generation(self):
        path = self.root / "turns.jsonl"
        payload = {"type": "agent-turn-complete", "last-assistant-message": "old"}
        path.write_text(json.dumps({"received_at": "2000-01-01T00:00:00+00:00", "payload": payload}) + "\n")
        self.assertIsNone(cx.find_completion(path, 1, 1_000_000_000))
        self.turn(path, message='{"title":"generated title"}')
        records = cx.read_turns(path)
        records[-1]["payload"].pop("input-messages")
        path.write_text("\n".join(json.dumps(item) for item in records) + "\n")
        self.assertIsNone(cx.find_completion(path, 1, 1_000_000_000))

    def test_task_number_and_contents_survive_reopening_metadata(self):
        state = self.state("tasks")
        for expected, contents in [(1, "first"), (2, "second")]:
            with cx.metadata_file(state, write=True) as (handle, meta):
                number, prompt = cx.store_task(state, meta, contents)
                cx.save_metadata(handle, meta)
            self.assertEqual(number, expected)
            self.assertIn(f"[cx:{expected:03d}]", prompt)
            self.assertEqual((state / "tasks" / f"{expected:03d}.md").read_text(), contents)

    def test_invalid_metadata_is_not_overwritten(self):
        state = self.state("invalid")
        path = state / "meta.json"
        path.write_text('{"next_task":true}')
        with self.assertRaises(cx.CxError):
            with cx.metadata_file(state, write=True):
                self.fail("invalid metadata was accepted")
        self.assertEqual(path.read_text(), '{"next_task":true}')

    def test_notify_records_completion_and_removes_chaining_environment(self):
        state = self.state("notify")
        environment = {"CX_STATE": str(state), "CX_CHAIN_NOTIFY": '["existing-notifier"]'}
        payload = json.dumps({"type": "agent-turn-complete", "last-assistant-message": "report"})
        with patch.dict(os.environ, environment), patch.object(cx.subprocess, "Popen") as launch:
            cx.notify([payload])
        self.assertEqual(cx.read_turns(state / "turns.jsonl")[0]["payload"]["last-assistant-message"], "report")
        self.assertEqual(launch.call_args.args[0], ["existing-notifier", payload])
        self.assertNotIn("CX_STATE", launch.call_args.kwargs["env"])
        self.assertNotIn("CX_CHAIN_NOTIFY", launch.call_args.kwargs["env"])

    def test_approval_detection_requires_choices(self):
        title = "Would you like to run the following command?"
        self.assertIsNone(cx.approval_request(title + "\nquoted in a conversation"))
        dialog = f"\x1b[32m{title}\x1b[0m\n$ npm test\n› 1. Yes, proceed\n  2. No, cancel"
        self.assertIn("npm test", cx.approval_request(dialog))

    def test_wait_reports_approval_once_and_then_completion(self):
        state = self.state("approval")
        with cx.metadata_file(state, write=True) as (handle, meta):
            meta.next_task = 2
            meta.sent_at["001"] = cx.now_iso()
            meta.approvals["request"] = {"first_seen": cx.now_iso(), "reported": False, "summary": "npm test"}
            cx.save_metadata(handle, meta)
        with patch.object(cx, "current_session", return_value=self.session), patch.object(cx, "pane_alive", return_value=True), patch.object(cx, "observe_approval", return_value=("request", True)):
            event = cx.wait_for(["approval"], None, 0)[0]
        self.assertEqual(event.code, 10)
        self.assertIn("npm test", event.message)
        with cx.metadata_file(state) as (_, meta):
            self.assertTrue(meta.approvals["request"]["reported"])
        self.turn(state / "turns.jsonl")
        with patch.object(cx, "current_session", return_value=self.session):
            self.assertEqual(cx.wait_for(["approval"], None, 0)[0].code, 0)

    def test_wait_reports_a_refused_turn_instead_of_waiting_for_a_timeout(self):
        state = self.state("blocked")
        with cx.metadata_file(state, write=True) as (handle, meta):
            meta.next_task = 2
            meta.sent_at["001"] = cx.now_iso()
            cx.save_metadata(handle, meta)
        with patch.object(cx, "current_session", return_value=self.session), patch.object(cx, "pane_alive", return_value=True), patch.object(cx, "observe_block", return_value=True):
            event = cx.wait_for(["blocked"], None, 3600)[0]
        self.assertEqual(event.code, 12)
        self.assertIn("작업 001", event.message)

    def test_wait_alerts_again_after_the_same_dialog_disappears_and_returns(self):
        state = self.state("approval")
        with cx.metadata_file(state, write=True) as (handle, meta):
            meta.next_task = 2
            meta.sent_at["001"] = cx.now_iso()
            cx.save_metadata(handle, meta)
        dialog = (
            "Would you like to run the following command?\n$ npm test\n"
            "1. Yes, proceed\n2. No, cancel\n"
        )
        screens = [dialog, dialog, dialog, "Ready for input", dialog, dialog]
        ticks = itertools.count(step=3)
        with (
            patch.object(cx, "current_session", return_value=self.session),
            patch.object(cx, "pane_alive", return_value=True),
            patch.object(cx, "tmux", side_effect=[
                subprocess.CompletedProcess([], 0, screen, "") for screen in screens
            ]),
            patch.object(cx.time, "monotonic", side_effect=lambda: next(ticks)),
            patch.object(cx.time, "sleep"),
        ):
            first = cx.wait_for(["approval"], None, 100)[0]
            second = cx.wait_for(["approval"], None, 100)[0]
        self.assertEqual([first.code, second.code], [10, 10])
        self.assertNotEqual(first.approval_id, second.approval_id)
        with cx.metadata_file(state) as (_, meta):
            self.assertEqual(len(meta.approvals), 2)
            self.assertFalse(meta.approvals[first.approval_id]["active"])
            self.assertTrue(meta.approvals[second.approval_id]["reported"])

    def test_approval_probes_share_the_active_occurrence_and_keep_legacy_records(self):
        dialog = (
            "Would you like to run the following command?\n$ npm test\n"
            "1. Yes, proceed\n2. No, cancel\n"
        )
        meta = cx.Metadata(pane_id="%1", next_task=2)
        first, second = cx.RequestProbe(), cx.RequestProbe()
        with (
            patch.object(cx, "tmux", return_value=subprocess.CompletedProcess([], 0, dialog, "")),
            patch.object(cx.time, "monotonic", side_effect=[0, 1, 3, 4]),
        ):
            fingerprint, _ = cx.observe_approval(meta, first)
            meta.approvals[fingerprint] = {
                "first_seen": cx.now_iso(), "reported": True, "summary": "npm test",
            }
            shared, confirmed = cx.observe_approval(meta, second)
            confirmed_first, _ = cx.observe_approval(meta, first)
            confirmed_second, _ = cx.observe_approval(meta, second)
        self.assertFalse(confirmed)
        self.assertEqual({shared, confirmed_first, confirmed_second}, {fingerprint})
        self.assertEqual(len(meta.approvals), 1)
        self.assertTrue(meta.approvals[fingerprint]["reported"])

    def test_two_waiters_share_one_new_approval_occurrence(self):
        dialog = (
            "Would you like to run the following command?\n$ npm test\n"
            "1. Yes, proceed\n2. No, cancel\n"
        )
        meta = cx.Metadata(pane_id="%1", next_task=2)
        first, second = cx.RequestProbe(), cx.RequestProbe()
        with (
            patch.object(cx, "tmux", return_value=subprocess.CompletedProcess([], 0, dialog, "")),
            patch.object(cx.time, "monotonic", side_effect=[0, 1, 3, 4]),
        ):
            cx.observe_approval(meta, first)
            cx.observe_approval(meta, second)
            first_event, _ = cx.observe_approval(meta, first)
            second_event, _ = cx.observe_approval(meta, second)
        self.assertEqual(first_event, second_event)
        self.assertEqual(len(meta.approvals), 1)

    def test_wait_alerts_when_a_different_dialog_replaces_a_previous_request(self):
        state = self.state("approval")
        with cx.metadata_file(state, write=True) as (handle, meta):
            meta.next_task = 2
            meta.sent_at["001"] = cx.now_iso()
            cx.save_metadata(handle, meta)
        def dialog(command):
            return (
                f"Would you like to run the following command?\n$ {command}\n"
                "1. Yes, proceed\n2. No, cancel\n"
            )
        screens = [dialog(command) for command in ["npm test", "npm test", "npm build", "npm build", "npm test", "npm test"]]
        ticks = itertools.count(step=3)
        with (
            patch.object(cx, "current_session", return_value=self.session),
            patch.object(cx, "pane_alive", return_value=True),
            patch.object(cx, "tmux", side_effect=[
                subprocess.CompletedProcess([], 0, screen, "") for screen in screens
            ]),
            patch.object(cx.time, "monotonic", side_effect=lambda: next(ticks)),
            patch.object(cx.time, "sleep"),
        ):
            events = [cx.wait_for(["approval"], None, 100)[0] for _ in range(3)]
        self.assertEqual([event.code for event in events], [10, 10, 10])
        self.assertEqual(len({event.approval_id for event in events}), 3)

    def test_failed_capture_does_not_retire_an_active_approval(self):
        meta = cx.Metadata(approvals={"event": {
            "first_seen": cx.now_iso(), "reported": True, "summary": "npm test",
        }})
        with patch.object(cx, "tmux", return_value=subprocess.CompletedProcess([], 1, "", "failed")):
            cx.observe_approval(meta, cx.RequestProbe())
        self.assertNotIn("active", meta.approvals["event"])

    def test_notify_config_follows_codex_home_without_falling_back(self):
        home = self.root / "home"
        default = home / ".codex"
        custom = home / "custom"
        default.mkdir(parents=True)
        custom.mkdir()
        (default / "config.toml").write_text('notify=["default-notifier"]\n')
        (custom / "config.toml").write_text('notify=["custom-notifier"]\n')
        for configured, expected in [
            ("", ["default-notifier"]),
            (str(custom), ["custom-notifier"]),
            ("~/custom", ["custom-notifier"]),
            (str(home / "missing"), []),
        ]:
            with self.subTest(codex_home=configured), patch.dict(
                os.environ, HOME=str(home), CODEX_HOME=configured,
            ):
                self.assertEqual(cx.chain_notify_config(), expected)

    def test_servers_keep_same_named_records_and_cleanup_separate(self):
        other = cx.Session("test", "test", ("test",), "/tmp/other-cx.sock")
        first = self.state("shared", {"pid": 2, "pid_started": "old"})
        second = cx.state_path(other, "shared")
        with cx.metadata_file(second, create=True) as (handle, meta):
            cx.save_metadata(handle, meta)
        self.assertNotEqual(first, second)
        self.assertEqual(cx.recorded_states(self.session), [first])
        with (
            patch.object(cx, "current_session", return_value=self.session),
            patch.object(cx, "windows", return_value=[]),
            patch.object(cx, "process_started", return_value=""),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cx.prune(argparse.Namespace(yes=True)), 0)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())

    def test_legacy_adoption_preserves_records_and_binds_them_to_one_server(self):
        name = "legacy"
        state = cx.session_state_path("test") / name
        with cx.metadata_file(state, create=True) as (handle, meta):
            meta.owner = {"pid": 2, "pid_started": "old"}
            cx.store_task(state, meta, "preserve this task")
            cx.save_metadata(handle, meta)
        (state / "turns.jsonl").write_text("preserve this report\n")
        other = cx.Session("test", "test", ("test",), "/tmp/other-cx.sock")
        self.assertNotEqual(cx.state_path(self.session, name), state)
        self.assertEqual(cx.recorded_states(self.session), [])
        with (
            patch.object(cx, "current_session", return_value=self.session),
            patch.object(cx, "windows", return_value=[]),
            redirect_stdout(io.StringIO()),
        ):
            cx.adopt_legacy(argparse.Namespace(name=name, state=None))
        self.assertEqual(cx.state_path(self.session, name), state)
        self.assertNotEqual(cx.state_path(other, name), state)
        self.assertEqual((state / "tasks/001.md").read_text(), "preserve this task")
        self.assertEqual((state / "turns.jsonl").read_text(), "preserve this report\n")
        before = (state / "meta.json").read_text()
        with patch.object(cx, "current_session", return_value=other), self.assertRaises(cx.CxError):
            cx.adopt_legacy(argparse.Namespace(name=name, state=None))
        self.assertEqual((state / "meta.json").read_text(), before)
        with self.assertRaises(cx.CxError):
            cx.purge_state(state, other, name)
        with (
            patch.object(cx, "current_session", return_value=self.session),
            patch.object(cx, "windows", return_value=[]),
            patch.object(cx, "process_started", return_value=""),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cx.prune(argparse.Namespace(yes=True)), 0)
        self.assertFalse(state.exists())

    def test_legacy_adoption_rejects_a_conflicting_scoped_record(self):
        state = cx.session_state_path("test") / "conflict"
        with cx.metadata_file(state, create=True) as (handle, meta):
            cx.save_metadata(handle, meta)
        before = (state / "meta.json").read_text()
        self.state("conflict")
        with patch.object(cx, "current_session", return_value=self.session), self.assertRaises(cx.CxError):
            cx.adopt_legacy(argparse.Namespace(name="conflict", state=None))
        self.assertEqual((state / "meta.json").read_text(), before)

    def test_group_legacy_selection_and_purge_leave_other_candidates_untouched(self):
        session = cx.Session("member", "group", ("group", "member", "peer"), self.session.socket_path)
        first = cx.session_state_path("member") / "shared"
        second = cx.session_state_path("peer") / "shared"
        for state in [first, second]:
            with cx.metadata_file(state, create=True) as (handle, meta):
                cx.save_metadata(handle, meta)
        before = (second / "meta.json").read_text()
        with (
            patch.object(cx, "current_session", return_value=session),
            patch.object(cx, "windows", return_value=[]),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(cx.CxError):
                cx.adopt_legacy(argparse.Namespace(name="shared", state=None))
            with self.assertRaises(cx.CxError):
                cx.adopt_legacy(argparse.Namespace(name="shared", state=str(self.root / "unrelated")))
            cx.adopt_legacy(argparse.Namespace(name="shared", state=str(first)))
            self.assertEqual(cx.state_path(session, "shared"), first)
            cx.stop(argparse.Namespace(name="shared", purge=True))
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.assertEqual((second / "meta.json").read_text(), before)

    def test_multi_wait_returns_all_reports_when_every_task_is_complete(self):
        for name in ["one", "two"]:
            state = self.state(name)
            with cx.metadata_file(state, write=True) as (handle, meta):
                meta.next_task = 2
                meta.sent_at["001"] = cx.now_iso()
                cx.save_metadata(handle, meta)
            self.turn(state / "turns.jsonl", message=name)
        with patch.object(cx, "current_session", return_value=self.session):
            events = cx.wait_for(["one", "two"], None, 0)
        self.assertEqual([event.message for event in events], ["one", "two"])

    def test_purge_rejects_symlinks_and_foreign_paths(self):
        foreign = self.root / "keep"
        foreign.mkdir()
        (foreign / "evidence").write_text("preserve")
        state = cx.state_path(self.session, "link")
        state.parent.mkdir(parents=True)
        state.symlink_to(foreign, target_is_directory=True)
        for path in [state, foreign]:
            with self.assertRaises(cx.CxError):
                cx.purge_state(path, self.session, "link")
        self.assertEqual((foreign / "evidence").read_text(), "preserve")

    def test_prune_preserves_unknown_and_live_owners(self):
        unknown = self.state("unknown")
        live = self.state("live", {"pid": 1, "pid_started": "current"})
        ended = self.state("ended", {"pid": 2, "pid_started": "old"})
        with patch.object(cx, "current_session", return_value=self.session), patch.object(cx, "windows", return_value=[]), patch.object(cx, "process_started", side_effect=lambda pid: "current" if pid == 1 else ""), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cx.prune(argparse.Namespace(yes=False)), 0)
            self.assertTrue(ended.exists())
            self.assertIn("ended", output.getvalue())
            self.assertEqual(cx.prune(argparse.Namespace(yes=True)), 0)
        self.assertTrue(unknown.exists())
        self.assertTrue(live.exists())
        self.assertFalse(ended.exists())

    def test_cli_rejects_invalid_timeout_before_opening_tmux(self):
        for value in ["-1", "nan", "inf"]:
            result = subprocess.run([sys.executable, str(SCRIPT), "wait", "task", "--timeout", value], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)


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

    def test_quoted_question_sentences_and_dialogs_are_not_pending_input(self):
        for screen in ('"Which YAML field should be used?"',
                       '"Would you like to run the following command?"',
                       '\n'.join('> ' + line for line in EXPANDED.splitlines()),
                       '\n'.join('> ' + line for line in APPROVAL.splitlines())):
            with self.subTest(screen=screen):
                self.assertIsNone(cx.question_request(screen))
                self.assertIsNone(cx.approval_request(screen))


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


class SubmitTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        for name in ("monotonic", "sleep"):
            replacement = patch.object(cx.time, name, getattr(self.clock, name))
            replacement.start()
            self.addCleanup(replacement.stop)
        saved = patch.object(cx, "save_metadata")
        saved.start()
        self.addCleanup(saved.stop)
        self.enters = 0

    def submit(self, screen):
        def tmux(*args, **kwargs):
            self.enters += args[0] == "send-keys"
            return subprocess.CompletedProcess(args, 0, screen(), "")

        with patch.object(cx, "tmux", tmux):
            cx.submit_codex_task(None, cx.Metadata(pane_id="%1", window_name="cx-dev"), 2)

    def test_enter_is_pressed_again_after_a_line_break(self):
        self.submit(lambda: "› Ask Codex\n" if self.enters == 3 else "› [cx:002] task\n")
        self.assertEqual(self.enters, 3)

    def test_a_task_left_in_the_input_box_is_an_error(self):
        with self.assertRaisesRegex(cx.CxError, "남아 있습니다") as raised:
            self.submit(lambda: "› [cx:002] task\n")
        self.assertEqual(raised.exception.code, 3)

    def test_enter_is_not_pressed_before_the_task_is_visible(self):
        with self.assertRaisesRegex(cx.CxError, "Enter를 누르지 않았습니다"):
            self.submit(lambda: "Would you like to run the following command?\n› 1. Yes, proceed\n")
        self.assertEqual(self.enters, 0)

    def test_the_input_box_is_told_apart_from_a_sent_message(self):
        sent = "› [cx:002] task\n\n• Working (1s • esc to interrupt)\n\n"
        for box, held in (("› Ask Codex to do anything\n", False), ("› long draft [cx:0\n  02] task\n", True)):
            result = subprocess.CompletedProcess([], 0, sent + box, "")
            with self.subTest(box=box), patch.object(cx, "tmux", return_value=result):
                self.assertEqual(cx.codex_input_holds("%1", "[cx:002]"), held)


class QuestionCompanionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.clock = FakeClock()
        self.screen = collapsed()
        self.approval_screen = ""
        self.session = cx.Session("test", "test", ("test",), "/tmp/cx-test.sock")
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

    def test_new_visible_bodies_report_but_known_pages_do_not(self):
        self.screen = collapsed(2)
        cx.wait_for(["dev"], None, 10)
        self.screen = EXPANDED
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 11)
        self.screen = SECOND
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 11)
        self.screen = lambda: EXPANDED if self.clock.elapsed < 8 else SECOND
        self.completion_at(12)
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 0)
        record = next(q for q in self.meta().questions.values() if q["active"])
        self.assertEqual(set(record["items"]), {"1", "2"})
        self.assertEqual(len(self.meta().questions), 3)

    def test_new_page_report_includes_only_currently_visible_body(self):
        self.screen = EXPANDED
        cx.wait_for(["dev"], None, 10)
        self.screen = SECOND
        event = cx.wait_for(["dev"], None, 0)[0]
        self.assertEqual(event.code, 11)
        self.assertIn("Should the value", event.message)
        self.assertNotIn("Which YAML field", event.message)

    def test_collapsing_a_reported_question_does_not_alert_again(self):
        self.screen = EXPANDED
        cx.wait_for(["dev"], None, 10)
        self.screen = collapsed(2)
        self.completion_at(8)
        self.assertEqual(cx.wait_for(["dev"], None, 0)[0].code, 0)
        self.assertEqual(len(self.meta().questions), 1)

    def test_disappearance_and_reappearance_create_a_new_occurrence(self):
        first = cx.wait_for(["dev"], None, 10)[0]
        self.screen = "Working"
        with self.assertRaises(cx.CxError) as raised:
            cx.wait_for(["dev"], None, 0)
        self.assertEqual(raised.exception.code, 124)
        self.screen = collapsed()
        second = cx.wait_for(["dev"], None, 10)[0]
        self.assertEqual(second.code, 11)
        self.assertNotEqual(first.question_id, second.question_id)
        self.assertFalse(self.meta().questions[first.question_id]["active"])
        self.assertTrue(self.meta().questions[second.question_id]["active"])

    def test_two_probes_share_one_new_question_occurrence(self):
        meta = self.meta()
        first, second = cx.RequestProbe(), cx.RequestProbe()
        cx.observe_question(meta, first)
        self.clock.sleep(1)
        cx.observe_question(meta, second)
        self.clock.sleep(2)
        first_id, first_confirmed = cx.observe_question(meta, first)
        second_id, second_confirmed = cx.observe_question(meta, second)
        self.assertTrue(first_confirmed)
        self.assertTrue(second_confirmed)
        self.assertEqual(first_id, second_id)
        self.assertEqual(len(meta.questions), 1)

    def test_concurrent_waiter_claim_suppresses_a_duplicate_question_alert(self):
        save = cx.save_metadata
        claimed = []

        def concurrent_claim(handle, meta):
            # Another waiter claims the confirmed occurrence before this waiter re-locks it.
            if not claimed and meta.questions:
                request_id, question = next(iter(meta.questions.items()))
                question["reported"] = True
                claimed.append(request_id)
            save(handle, meta)

        self.completion_at(8)
        with patch.object(cx, "save_metadata", side_effect=concurrent_claim):
            self.assertEqual(cx.wait_for(["dev"], None, 10)[0].code, 0)
        self.assertEqual(len(claimed), 1)
        self.assertTrue(self.meta().questions[claimed[0]]["reported"])

    def test_two_probes_share_a_replacement_question_occurrence(self):
        cx.wait_for(["dev"], None, 10)
        meta = self.meta()
        self.screen = collapsed(2)
        first, second = cx.RequestProbe(), cx.RequestProbe()
        cx.observe_question(meta, first)
        cx.observe_question(meta, second)
        self.clock.sleep(2)
        first_id, first_confirmed = cx.observe_question(meta, first)
        second_id, second_confirmed = cx.observe_question(meta, second)
        self.assertTrue(first_confirmed)
        self.assertTrue(second_confirmed)
        self.assertEqual(first_id, second_id)
        self.assertEqual(len(meta.questions), 2)
        self.assertEqual(sum(q["active"] for q in meta.questions.values()), 1)

    def test_failed_capture_preserves_the_active_occurrence_and_probe(self):
        event = cx.wait_for(["dev"], None, 10)[0]
        meta = self.meta()
        probe = cx.RequestProbe(fingerprint=meta.questions[event.question_id]["fingerprint"])
        before = cx.asdict(meta)
        with patch.object(cx, "tmux", return_value=subprocess.CompletedProcess([], 1, "", "failed")):
            self.assertEqual(cx.observe_question(meta, probe), ("", False))
        self.assertEqual(cx.asdict(meta), before)
        self.assertEqual(probe.fingerprint, meta.questions[event.question_id]["fingerprint"])

    def test_same_question_in_a_new_task_is_a_new_occurrence(self):
        first = cx.wait_for(["dev"], None, 10)[0]
        with cx.metadata_file(self.root / "dev", write=True) as (handle, meta):
            meta.next_task = 3
            meta.sent_at["002"] = self.clock.iso()
            cx.save_metadata(handle, meta)
        second = cx.wait_for(["dev"], None, 10)[0]
        self.assertNotEqual(first.question_id, second.question_id)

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
        data.pop("questions", None)
        path.write_text(json.dumps(data))
        self.assertEqual(self.meta().questions, {})

    def test_empty_questions_preserve_legacy_metadata_shape(self):
        path = self.root / "dev" / "meta.json"
        original = path.read_text()
        self.assertNotIn("questions", json.loads(original))
        with cx.metadata_file(path.parent, write=True) as (handle, meta):
            cx.save_metadata(handle, meta)
        self.assertEqual(path.read_text(), original)

    def test_invalid_question_metadata_is_rejected_without_overwriting(self):
        cx.wait_for(["dev"], None, 10)
        path = self.root / "dev" / "meta.json"
        valid = json.loads(path.read_text())
        for field, value in [("count", True), ("count", 0), ("active", "yes"),
                             ("reported", 1), ("items", {"0": "invalid"}),
                             ("items", {"2": "outside count"}), ("body", [])]:
            with self.subTest(field=field, value=value):
                data = json.loads(json.dumps(valid))
                next(iter(data["questions"].values()))[field] = value
                original = json.dumps(data)
                path.write_text(original)
                with self.assertRaises(cx.CxError):
                    self.meta()
                self.assertEqual(path.read_text(), original)


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class TmuxTests(unittest.TestCase):
    def test_servers_groups_legacy_handoff_and_cleanup(self):
        with tempfile.TemporaryDirectory(prefix="cx-tmux-", dir="/tmp") as temporary:
            root = Path(temporary).resolve()
            home = root / "home"
            home.mkdir()
            binary = root / "bin"
            binary.mkdir()
            stub = binary / "codex"
            stub.write_text(f"#!{sys.executable}\n" + '''import json, os, subprocess, sys, tomllib, tty
args = sys.argv[1:]
notify = next(tomllib.loads(value)["notify"] for value in args if value.startswith("notify="))
def report(prompt):
    payload = {"type":"agent-turn-complete", "client":"codex-tui", "thread-id":"fixture", "input-messages":[prompt], "last-assistant-message":"fixture report"}
    subprocess.run([*notify, json.dumps(payload)], check=True)
print("fixture Codex ready", flush=True)
report(args[-1])
tty.setraw(sys.stdin.fileno())
print("\\x1b[?2004h\\r\\n› ", end="", flush=True)
typed, enters = b"", 0
while char := sys.stdin.buffer.read(1):
    if char != b"\\r":
        typed += char
        if typed.endswith(b"\\x1b[201~"):
            assert typed.startswith(b"\\x1b[200~")
            typed = typed[6:-6]
            print(typed.decode(), end="", flush=True)
        continue
    enters += 1
    # The first Enter becomes a line break, as in a Codex that is too busy
    if enters == 1:
        print("\\r\\n  ", end="", flush=True)
        continue
    print("\\r\\n› ", end="", flush=True)
    report(typed.decode())
    typed = b""
''')
            stub.chmod(0o755)
            socket = str(root / "tmux.sock")
            sockets = [socket]
            environment = os.environ.copy()
            environment.update(
                HOME=str(home), CODEX_HOME=str(home / ".codex"),
                XDG_STATE_HOME=str(root / "state"),
                PATH=str(binary) + os.pathsep + environment["PATH"],
            )
            for name in ["TMUX", "TMUX_PANE", "CX_STATE", "CX_CHAIN_NOTIFY", "CLAUDE_PID", "CLAUDE_CODE_SESSION_ID"]:
                environment.pop(name, None)
            tmux = shutil.which("tmux")
            created = subprocess.run([tmux, "-S", socket, "-f", "/dev/null", "new-session", "-d", "-s", "fixture", "-x", "120", "-y", "40", "/bin/sleep 300"], env=environment, capture_output=True, text=True)
            self.assertEqual(created.returncode, 0, created.stderr)
            try:
                subprocess.run([tmux, "-S", socket, "set-option", "-g", "default-shell", "/bin/sh"], env=environment, check=True)
                identity = subprocess.check_output([tmux, "-S", socket, "display-message", "-p", "-t", "fixture", "#{pid}\t#{pane_id}"], env=environment, text=True).strip().split("\t")
                environment.update(TMUX=f"{socket},{identity[0]},0", TMUX_PANE=identity[1])

                def invoke(*arguments, input=None, expected=0, env=None):
                    result = subprocess.run([sys.executable, str(SCRIPT), *arguments], input=input, env=env or environment, capture_output=True, text=True, timeout=20)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    return result.stdout

                invoke("start", "worker", "--cd", str(root), "--task", "-", "--", "-s", "read-only", "-a", "on-request", input="first task")
                self.assertIn("fixture report", invoke("wait", "worker", "--timeout", "10"))
                state = next((root / "state/cx/servers").glob("*/fixture/worker"))
                self.assertEqual((state / "tasks/001.md").read_text(), "first task")
                self.assertIn("쉬는 중", invoke("ls"))
                subprocess.run([tmux, "-S", socket, "new-session", "-d", "-s", "peer", "-t", "fixture"], env=environment, check=True)
                self.assertIn("worker", invoke("ls", "--all"))
                self.assertIn("fixture report", invoke("run", "worker", "--timeout", "10", input="follow-up"))
                self.assertEqual((state / "tasks/002.md").read_text(), "follow-up")

                second_socket = str(root / "second.sock")
                sockets.append(second_socket)
                subprocess.run([
                    tmux, "-S", second_socket, "-f", "/dev/null", "new-session", "-d",
                    "-s", "fixture", "/bin/sleep 300",
                ], env=environment, check=True)
                subprocess.run([
                    tmux, "-S", second_socket, "set-option", "-g", "default-shell", "/bin/sh",
                ], env=environment, check=True)
                second_identity = subprocess.check_output([
                    tmux, "-S", second_socket, "display-message", "-p", "-t", "fixture",
                    "#{pid}\t#{pane_id}",
                ], env=environment, text=True).strip().split("\t")
                second_environment = dict(
                    environment, TMUX=f"{second_socket},{second_identity[0]},0",
                    TMUX_PANE=second_identity[1],
                )
                invoke("start", "worker", "--cd", str(root), "--task", "-", input="other server", env=second_environment)
                self.assertIn("fixture report", invoke("wait", "worker", "--timeout", "10", env=second_environment))
                second_state = next(path for path in (root / "state/cx/servers").glob("*/fixture/worker") if path != state)
                self.assertEqual((second_state / "tasks/001.md").read_text(), "other server")

                legacy = root / "state/cx/fixture/legacy"
                with cx.metadata_file(legacy, create=True) as (handle, meta):
                    meta.window_name = "cx-legacy"
                    meta.cwd = str(root)
                    meta.started_at = cx.now_iso()
                    number, prompt = cx.store_task(legacy, meta, "legacy task")
                    meta.sent_at[f"{number:03d}"] = cx.now_iso()
                    cx.save_metadata(handle, meta)
                notifier = [sys.executable, str(SCRIPT), "notify"]
                override = "notify=[" + ",".join(cx.toml_string(part) for part in notifier) + "]"
                legacy_pane = subprocess.check_output([
                    tmux, "-S", socket, "new-window", "-d", "-P", "-F", "#{pane_id}",
                    "-t", "fixture:", "-n", "cx-legacy", "-e", f"CX_STATE={legacy}",
                    "-e", "CX_CHAIN_NOTIFY=[]", "--",
                    sys.executable, str(stub), "-c", override, prompt,
                ], env=environment, text=True).strip()
                with cx.metadata_file(legacy, write=True) as (handle, meta):
                    meta.pane_id = legacy_pane
                    cx.save_metadata(handle, meta)
                self.assertIn("기록 미연결", invoke("ls"))
                invoke("adopt-legacy", "legacy")
                self.assertIn("fixture report", invoke("wait", "legacy", "--timeout", "10"))
                self.assertIn("fixture report", invoke("run", "legacy", "--timeout", "10", input="legacy follow-up"))
                self.assertEqual((legacy / "tasks/002.md").read_text(), "legacy follow-up")
                invoke("adopt-legacy", "legacy", env=second_environment, expected=1)
                invoke("stop", "legacy", "--purge")
                self.assertFalse(legacy.exists())

                invoke("stop", "worker")
                self.assertTrue(state.exists())
                invoke("wait", "worker", "003", "--timeout", "0", expected=1)
                invoke("start", "worker", "--cd", str(root), "--task", "-", input="restart")
                self.assertEqual((state / "tasks/003.md").read_text(), "restart")
                self.assertIn("fixture report", invoke("wait", "worker", "--timeout", "10"))
                invoke("stop", "worker", "--purge")
                self.assertFalse(state.exists())
                self.assertTrue(second_state.exists())
                self.assertIn("worker", invoke("ls", env=second_environment))
                invoke("stop", "worker", "--purge", env=second_environment)
            finally:
                for server_socket in sockets:
                    subprocess.run([tmux, "-S", server_socket, "kill-server"], env=environment, capture_output=True)


REFUSAL = """\
› [cx:002] 작업 설명 파일을 읽고 그대로 수행하라: /tmp/task.md
• 작업 설명 파일을 먼저 읽겠습니다.
    ▸ Ran 3 commands
ⓘ This content can’t be shown
  We take extra care with some cybersecurity requests. If you’re doing authorized security work, apply for Daybreak to get broader access.
  Learn more: https://help.openai.com/en/articles/20001326
› Ask Codex to do anything
  gpt-6.3-astra ↑ high │ ctx ━━━━ 30%
"""


class BlockTests(unittest.TestCase):
    def test_a_notice_after_the_task_marker_is_a_refusal(self):
        self.assertTrue(cx.blocked_request(REFUSAL, 2))

    def test_a_notice_from_an_earlier_task_is_ignored(self):
        self.assertFalse(cx.blocked_request(REFUSAL + "› [cx:003] next\n• working\n", 3))

    def test_work_that_resumed_after_the_notice_is_not_a_refusal(self):
        self.assertFalse(cx.blocked_request(REFUSAL + "• 이어서 진행하겠습니다.\n", 2))

    def test_a_task_without_its_marker_on_screen_is_not_judged(self):
        self.assertFalse(cx.blocked_request(REFUSAL, 5))

    def test_colored_output_is_matched_without_escape_codes(self):
        self.assertTrue(cx.blocked_request(REFUSAL.replace("This content", "\x1b[1mThis content"), 2))


if __name__ == "__main__":
    unittest.main()
