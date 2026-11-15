# CX Tools

`cx`는 현재 tmux 세션에 Codex 대화형 창을 열고, 작업을 전달하거나 완료·승인 대기를 확인하는 도구다. 사용자는 `cx-<이름>` 창에서 진행을 보고 직접 대화할 수 있다.

에이전트 호출은 Codex에서 `$cx-tools`, Claude Code에서 `/cx-tools`를 사용한다. 실행 지침은 [SKILL.md](SKILL.md), 실행 파일은 [scripts/cx](scripts/cx)에 있다.

## 설치

Python 3.11 이상, tmux와 로그인된 Codex CLI가 필요하다. macOS·Linux 등 Unix 환경에서 사용한다. 스킬 설치는 [저장소 안내](../README.md#설치)를 따른다.

전체 저장소를 설치했다면 실행 파일을 바로 쓸 수 있다.

```bash
~/.yon-skills/cx-tools/scripts/cx --help
```

`cx`라는 명령으로 쓰려면 PATH에 포함된 폴더에 연결한다. 기존 `cx` 경로가 있으면 그대로 둔다.

```bash
mkdir -p ~/.local/bin
if [ ! -e ~/.local/bin/cx ] && [ ! -L ~/.local/bin/cx ]; then
  ln -s ~/.yon-skills/cx-tools/scripts/cx ~/.local/bin/cx
fi
```

개별 스킬 설치에서는 실제 설치 폴더의 `scripts/cx`를 사용한다. `~/.claude/bin/cx`가 이미 있더라도 자동으로 바꾸지 않는다. `command -v cx`로 실행할 파일을 확인한다.

## 사용

tmux 세션 안에서 시작한다. 작업 설명에는 목적·수정 범위·보존할 파일·검증 방법·보고 형식을 적는다.

```bash
cx start review --cd /path/to/repository --task - -- -s read-only -a on-request <<'TASK'
현재 변경을 검토해줘. 작업 트리는 수정하지 마.
실제로 고쳐야 할 문제와 파일 위치, 수행한 검사, 미확인 사항을 짧게 보고해줘.
TASK
cx wait review --timeout 600
```

파일 수정은 `-s workspace-write`로 시작한다. 같은 저장소를 여러 창에서 수정할 때는 `--worktree`로 작업 폴더를 나눈다.

```bash
cx start fix --cd /path/to/repository --task task.md -- --worktree -s workspace-write -a on-request
cx wait fix --timeout 600
cx run fix follow-up.md --timeout 600
```

`run`은 기존 대화에 작업을 보내고 기다린다. 파일을 생략하거나 `-`를 쓰면 stdin에서 읽는다. `--model`, `--effort`, `--tier`는 `start`의 `--` 앞에, Codex 자체 옵션은 뒤에 둔다. 지원 옵션은 설치한 `codex --help`로 확인한다. 사용자가 직접 승인하려면 `--` 뒤에 `-c 'approvals_reviewer="user"'`를 추가한다.

| 명령 | 동작 |
| --- | --- |
| `start NAME --cd DIR --task FILE` | `cx-NAME` 창을 열고 첫 작업 전달 |
| `send NAME [FILE]` | 다음 작업 전달 |
| `run NAME [FILE] --timeout SECONDS` | 다음 작업 전달 후 완료·승인 대기 |
| `wait NAME [NNN] --timeout SECONDS` | 마지막 작업 또는 번호로 지정한 작업 대기 |
| `wait NAME1 NAME2 --timeout SECONDS` | 먼저 발생한 새 완료·승인 이벤트 확인 |
| `peek NAME -n 30` | 문제 진단용 화면 확인 |
| `ls` / `ls --all` | 열린 창 상태 / 닫힌 창을 포함한 기록과 소유자 상태 |
| `reset-thread NAME` | 잘못 저장된 완료 감지용 thread ID 초기화 |
| `stop NAME` / `stop NAME --purge` | 창 닫기 / 창을 닫고 해당 이름의 기록 삭제 |
| `prune` / `prune --yes` | 정리 후보 미리보기 / 후보 기록 삭제 |

이름은 `review`, `fix`처럼 구분해서 쓴다. `wait`의 두 번째 숫자 인자는 작업 번호로 해석하므로 여러 창 이름을 모두 숫자로 짓지 않는다. `wait`·`run`의 기본 제한 시간은 3,600초다.

| 종료코드 | 의미 |
| --- | --- |
| `0` | Codex 턴 완료. 보고 내용과 실제 결과는 따로 검토한다. |
| `10` | 승인 대기. 요청을 사용자에게 알리고 `wait`를 다시 실행한다. |
| `3` | 창 종료 또는 상태 없음 |
| `124` | 대기 시간 초과. Codex 창은 계속 실행된다. |

여러 창을 기다리면 대기 시작 전에 완료된 작업은 건너뛴다. 모두 이미 완료되었으면 각 보고를 출력한다. 완료를 확인한 이름은 다음 대기 목록에서 뺀다. 이미 알린 승인 요청이 화면에 남아 있으면 제한 시간 계산을 멈춘다. 에이전트는 호스트의 백그라운드 실행 기능으로 대기하고 결과를 확인한다.

완료는 Codex의 `agent-turn-complete` notify 이벤트로 감지한다. 승인 대기는 영어 TUI의 문구를 확인하므로 화면 형식이나 언어가 바뀌면 놓칠 수 있다. 대기가 막힌 것 같으면 `peek`으로 진단한다.

## 기록과 정리

작업 설명·보고·창 정보는 `${XDG_STATE_HOME:-~/.local/state}/cx/세션/이름`에 저장된다. tmux 그룹 세션은 같은 기록 공간을 공유하고, 기존 멤버 세션 경로도 읽는다. 종료한 이름을 다시 시작하면 작업 번호와 보고를 유지한다. 실행할 때 notify를 연결하며 `~/.codex/config.toml`의 기존 notify 명령도 이어서 호출한다. 이 파일은 수정하지 않는다. 현재 도구는 `CODEX_HOME`이 다른 폴더를 가리켜도 기본 경로에서 notify 설정을 읽는다.

`stop NAME --purge`는 해당 이름의 기록을 지우므로 자신의 작업에 속하고 더 보존할 필요가 없는 기록에만 쓴다. `prune`은 창이 닫혔고 기록된 소유자 프로세스가 끝난 항목만 후보로 보여준다. 소유자를 모르는 기록은 남긴다. Claude의 `CLAUDE_PID`·`CLAUDE_CODE_SESSION_ID`가 없으면 소유자 확인이 제한될 수 있다. Codex가 만든 worktree는 이 명령으로 삭제되지 않는다.

## 검증

```bash
python3 -m unittest discover -s cx-tools/scripts/tests -v
```

임시 상태 폴더와 가짜 Codex 프로세스를 사용한다. tmux가 있으면 별도 소켓의 격리된 세션에서 시작·대기·후속 전달·정리까지 검사하며, 실제 모델 호출은 하지 않는다.
