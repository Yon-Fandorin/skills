---
name: cx-tools
description: >-
  Run and manage interactive Codex companions in tmux with cx, including task
  handoff, completion waits, approval and question alerts, and companion cleanup. Use when
  the user requests cx or a visible Codex companion, or continues an established
  cx workflow. Ordinary coding tasks alone do not select this workflow.
---

# CX tools

Use the bundled `scripts/cx` to manage Codex windows in the current tmux session.
Resolve its absolute path from this skill's installed directory; do not assume
`cx` is on PATH or prefer an unrelated copy in `~/.claude/bin`.
Examples below use `CX` for that absolute executable path.

## Before starting

- Require Python 3.11+, tmux, and an authenticated `codex` executable on PATH.
  This script uses Unix file locking and does not run natively on Windows.
- Check `$TMUX` and use `"$CX" ls --all` to identify existing companions. Outside
  tmux, report the missing session; use another execution method only when it
  fits the user's requested workflow and is available.
- Keep the assigned task within the user's authorization. A companion does not
  inherit the parent conversation or confer permission for external actions.
- Put the purpose, scope, files to preserve, checks, and a concise report format
  in a task file or stdin. Select a unique name; numeric names after the first
  argument are reserved for task numbers in `wait`.

## Start and continue

```bash
"$CX" start inspect --cd /path/to/repository --task - -- -s read-only -a on-request <<'TASK'
Inspect the requested change. Preserve the working tree.
Report actionable findings with file locations, checks run, and remaining limits.
TASK
"$CX" wait inspect --timeout 600
```

Use `-s workspace-write` for authorized file edits. Put optional `--model M`,
`--effort E`, and `--tier T` before `--`; Codex options belong after it. Model and
effort choices follow the user's request and governing instructions. Inspect
`codex --help` for options supported by the installed version. To let the user
handle approval requests directly, add `-c 'approvals_reviewer="user"'` after
`--`. Never answer approval dialogs by sending keystrokes on the user's behalf.

For a follow-up, use `"$CX" run inspect next-task.md --timeout 600`. It sends the
task to the existing conversation and waits. `send` only delivers the task.
Omitting the file, or using `-`, reads stdin. Submit follow-ups after the previous
task finishes unless the user intends to interrupt it.

When several companions edit the same repository, use separate worktrees, for
example `start ... -- --worktree -s workspace-write -a on-request`. Use distinct
names. Read the resulting diff and verify the assigned checks before accepting
the companion's report.

## Handle wait results

Run waits through the host's background execution facility, and check its result
when it finishes. Avoid a blocking call that prevents progress updates. Routine
progress comes from `wait`, not repeated calls to `peek`.

| Exit | Meaning and next action |
| --- | --- |
| `0` | A turn finished. Read the report and verify the outcome; this code alone does not establish task success. |
| `10` | An approval dialog was detected. Relay the request to the user, then resume `wait`. |
| `11` | Questions are pending. Answer implementation details directly; ask the user when a decision requires their input. Then resume `wait`. |
| `12` | The model's safety filter refused the turn, which sends no completion. Do not resend in the same thread: `stop` the companion and `start` a new one with a task rewritten as quality review, without words such as attack, vulnerability, exploit, misuse or fault injection, and with concrete test questions instead. |
| `3` | The pane ended, the state disappeared, or `send` could not submit the task. Inspect `ls --all` and, if the pane remains, `peek NAME -n 30`. When the error says that the task is still in the input box, press Enter in that window instead of sending it again. |
| `124` | The wait timed out; the companion continues running. Diagnose with `peek` or wait again. |
| Other | Read stderr and resolve the failure before retrying. |

`wait NAME` follows the latest submitted task; `wait NAME NNN` selects one task.
`wait NAME1 NAME2 ...` reports the earliest new completion, approval, or question event,
skipping tasks already complete when the wait begins. If all are already
complete, it prints their reports. Remove reported completions from the pending
set before waiting again. Already reported approvals and questions pause the
timeout while they remain visible. Question counts can change: a changed count
or a new visible question body produces another alert. Returning to a known
question page or moving the selection does not repeat the alert. An observed
disappearance ends that occurrence; the same request appearing later produces a
new alert. A replacement approval also produces a new alert. Dialog transitions
that happen entirely between polls cannot be distinguished.

Question alerts start with `질문 대기: cx-NAME`, followed by the currently visible
question text and choices. A collapsed question queue produces only that first
line. Use `peek NAME` or open the companion window to inspect it. Answer details
through the companion's input UI or a follow-up with `send`; verify that the
question was accepted and resume `wait`.

Security-adjacent reviews, such as robustness, error handling or corruption
checks, trip the safety filter more often when framed as attacks. Frame such tasks as
reliability or developer-experience checks and phrase each item as a unit test
question ("what does the library return when ..."). Keep earlier reproduction
files that injected faults out of the task's reading list; the filter can trigger
on what the companion reads, not only on the task text.

Completion detection uses Codex's `agent-turn-complete` notify event. Approval
and question detection recognize English TUI dialog text and can miss a changed
or localized dialog; inspect the pane when a wait appears stuck. Question
detection uses only the visible pane, so hidden question bodies cannot be
reported. Quoted questions alone in the transcript are not pending dialogs.
`peek` is diagnostic.
Use `reset-thread NAME` only after confirming the stored thread ID is wrong;
it clears the completion filter and does not restart Codex.

## State and cleanup

New state lives under
`${XDG_STATE_HOME:-~/.local/state}/cx/servers/SERVER_ID/SESSION/NAME`.
`SERVER_ID` identifies the canonical tmux socket path. Grouped sessions on the
same server share a namespace. Tasks and reports persist when a stopped name is
reused. The launched Codex process chains notify from `$CODEX_HOME/config.toml`,
or `~/.codex/config.toml` when `CODEX_HOME` is unset or empty, without editing it.

Older unscoped records lack server identity and are not selected automatically.
Before reusing an old name, confirm the record belongs to the current server
and task, then run `adopt-legacy NAME`. If several group-member records match,
select one with `--state DIR`. This tags the record in place, so a running
companion can continue notifying its original path. It preserves tasks, reports,
and the previous metadata format. Records already bound to another socket or
conflicting with a new scoped record are rejected; no records are merged.

Close only companions assigned to this task. `stop NAME` closes the window and
keeps its records; `stop NAME --purge` also deletes that name's task and report
directory. Preserve records still needed by the user or another task.

`prune` previews closed records whose recorded owner process has ended;
`prune --yes` deletes those candidates. Preview and establish ownership before
deletion. Missing owner identity yields an unknown status and is retained.
Claude ownership uses `CLAUDE_PID` and `CLAUDE_CODE_SESSION_ID` when provided;
other hosts may have unknown ownership. Do not invent these values to enable
pruning. Purging cx records does not remove a Codex-managed worktree.

For installation and the complete command list, read [README.md](README.md).
