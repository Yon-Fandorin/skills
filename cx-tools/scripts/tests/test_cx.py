"""Exercise cx with temporary records and an isolated tmux server, without a model."""

import argparse
from contextlib import redirect_stdout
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
        first, second = cx.ApprovalProbe(), cx.ApprovalProbe()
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
        first, second = cx.ApprovalProbe(), cx.ApprovalProbe()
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
            cx.observe_approval(meta, cx.ApprovalProbe())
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
            stub.write_text(f"#!{sys.executable}\n" + '''import json, os, subprocess, sys, tomllib
args = sys.argv[1:]
notify = next(tomllib.loads(value)["notify"] for value in args if value.startswith("notify="))
def report(prompt):
    payload = {"type":"agent-turn-complete", "client":"codex-tui", "thread-id":"fixture", "input-messages":[prompt], "last-assistant-message":"fixture report"}
    subprocess.run([*notify, json.dumps(payload)], check=True)
print("fixture Codex ready", flush=True)
report(args[-1])
for line in sys.stdin:
    if line.strip().startswith("[cx:"):
        report(line.strip())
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


if __name__ == "__main__":
    unittest.main()
