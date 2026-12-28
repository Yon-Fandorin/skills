# cx

`cx`는 현재 tmux 세션에 `cx-<이름>` 창을 열고 작업을 전달하며 작업 결과와 승인·질문 대기를 알리는 Python CLI다. 기본 앱은 Codex다. `cx start 이름 --app yo`로 yo를 열 수 있다.

## 설치

Python 3.11 이상과 tmux가 필요하다. 사용할 앱의 실행 파일(`codex` 또는 `yo`)이 PATH에 있어야 한다. 아래 `<repo>`를 이 저장소의 절대 경로로 바꾼다.

```sh
mkdir -p ~/.claude/bin
ln -s <repo>/tools/cx ~/.claude/bin/cx
```

`~/.claude/bin`을 PATH에 포함하고 tmux 안에서 실행한다. Codex를 열면 해당 프로세스에만 notify 설정을 넘기며 기존 notify 명령도 연결한다. `cx`는 yo를 열 때 Codex 설정을 읽지 않으며, 어느 앱을 열어도 전역 설정 파일을 수정하지 않는다.

`--app yo`에는 `--prompt`, `--notify-command`와 [아래 알림 형식](#yo-창)을 지원하는 yo가 필요하다.

## 명령

| 명령 | 동작 |
| --- | --- |
| `cx start 이름 [옵션] [-- 앱 옵션]` | 백그라운드 tmux 창을 연다. `--app codex\|yo`, `--cd DIR`, `--task FILE\|-`, `--model M`, `--effort E`를 받는다. `--tier T`는 Codex 전용이다. |
| `cx send 이름 [FILE\|-]` | 작업을 파일로 저장하고 Codex에는 파일 경로를, yo에는 본문을 보낸다. 파일 생략 또는 `-`는 stdin이다. |
| `cx run 이름 [FILE\|-] [--timeout 초]` | 작업 전달 후 그 작업의 결과·승인·질문을 기다린다. |
| `cx wait 이름... [--timeout 초]` | 각 창의 마지막 작업을 기다리고 먼저 감지한 결과·승인·질문 하나를 출력한다. 모두 이미 완료됐다면 각 보고를 출력한다. |
| `cx wait 이름 NNN [--timeout 초]` | 특정 작업 번호를 기다린다. 번호는 이름 하나일 때만 지정한다. |
| `cx peek 이름 [-n 줄수]` | 화면 끝부분을 출력한다. 기본값은 40줄이다. |
| `cx ls` | 창별 pane, 보낸 작업 수, 완료 알림 수, 생존 여부, 작업·승인·질문 상태를 출력한다. |
| `cx ls --all` | 닫힌 창을 포함한 기록과 주인 세션 상태를 출력한다. 이 목록에는 작업·질문 상태 열이 없다. |
| `cx reset-thread 이름` | 잘못 기록된 완료 알림의 thread ID 연결을 초기화한다. |
| `cx stop 이름 [--purge]` | 창을 닫는다. `--purge`는 해당 이름의 기록도 삭제한다. |
| `cx prune [--yes]` | 주인 세션이 끝나고 창도 닫힌 기록을 미리 보여 준다. `--yes`는 후보 기록을 삭제한다. |
| `cx notify` | 앱의 알림을 받는 내부 명령이다. |
| `cx --help` | 옵션과 종료코드를 출력한다. 내부 명령 `notify`를 제외한 각 명령의 `--help`도 사용할 수 있다. |

```sh
cx start dev --cd /path/to/project --task task.md
cx start review --app yo --cd /path/to/project --task review.md -- --fullscreen
cx run dev next.md --timeout 600
cx wait dev review --timeout 600
cx peek dev -n 80
```

`wait`와 `run`의 시간 제한 기본값은 3600초다. 상태와 작업·알림 기록은 `${XDG_STATE_HOME:-~/.local/state}/cx/<tmux 세션 또는 그룹>/<이름>/`에 보관한다. 새로 만드는 이름별 기록 폴더는 소유자만 열 수 있다. 기존 폴더의 권한은 바꾸지 않는다. 앱이 기록되지 않은 기존 창은 Codex로 처리한다.

## yo 창

`--cd`로 tmux 창의 작업 폴더를 정한다. `cx start`에 `--task`를 주면 창의 셸이 작업 파일을 읽어 `[cx:NNN]` 한 줄과 본문을 yo의 `--prompt`로 넘긴다. yo가 준비되면 첫 글을 보낸다. 첫 작업의 본문은 프로세스 목록에 보일 수 있다.

`cx send`와 `cx run`은 작업 번호와 본문을 붙여 넣고 Enter를 누른다. 파일이나 스킬 이름으로 끝나는 글도 바로 보내도록 끝에 줄바꿈 하나를 둔다. 기록 파일에는 원문을 보관한다.

관리형 모델이 작업 중일 때 보낸 글은 진행 중인 턴에 합쳐질 수 있다. `cx`는 알림의 `inputs`에 담긴 각 글의 첫머리에서 작업 번호를 찾는다. 두 작업이 한 턴에 들어가면 두 번호로 각각 `wait`해도 같은 답과 종료코드를 받는다. 별도 답이 필요하면 앞 작업이 끝난 뒤 다음 작업을 보낸다.

`--model`에는 yo에서 쓰는 참조를 적는다. `cx`는 이 값과 `--effort` 값을 그대로 전달한다. `--tier`를 주면 창을 열기 전에 인자 오류로 끝난다. `--` 뒤의 인자는 순서와 내용 그대로 yo에 넘긴다. `--add-dir`는 해당 폴더의 쓰기도 허용하므로 필요할 때만 직접 지정한다. 현재 yo에서 `--effort`와 `--add-dir`는 Codex 연결에서만 쓸 수 있다.

```sh
cx start docs --app yo --effort low -- --add-dir ../docs
cx run docs review.md --timeout 600
```

yo 창의 상태는 `--notify-command`가 표준 입력으로 받는 JSON으로 판단한다. `peek`로 화면을 직접 확인할 수 있다.

| 알림 | `wait`와 `run`의 동작 |
| --- | --- |
| `turn-finished` | 마지막 답을 출력한다. 답이 없어도 완료로 처리한다. |
| `turn-failed`, `turn-interrupted` | 실패와 중단을 구분한다. 실패 이유와 마지막 답이 있으면 둘 다 출력한다. |
| `input-rejected` | `inputs`에 든 글이 턴으로 이어지지 못한 이유를 출력한다. |
| `session-stopped` | 결과가 없는 작업을 기다리면 종료코드 4를 받는다. 연결이 끊긴 뒤 보낸 작업도 마찬가지다. `ls`에는 세션 중단으로 표시한다. 공용 서버에서는 작업이 계속될 수 있다. |
| `session-resumed` | 세션 중단 표시를 지운다. 앞서 기다리던 작업도 결과가 도착하면 같은 번호로 다시 확인할 수 있다. |
| `approval-needed`, `question-needed` | 공개된 제목·본문·선택지를 한 번 알린다. 비공개 질문이 있으면 yo 창에서 확인한다. |
| `turn-resumed` | 승인·질문 대기가 끝나 시간 제한을 다시 적용한다. |

`turn-finished`의 `background`가 양수이고 `automatic_reports`가 `true`일 때만 완료 알림부터 최대 10초 동안 자동 후속 턴의 결과를 기다린다. 그 안에 같은 대화의 바로 다음 턴이 끝나고 `inputs`가 빈 목록이면 그 결과를 앞 작업에 연결한다. 창에 직접 친 글이나 새 작업의 답은 앞 작업에 붙이지 않는다.

10초가 지나면 마지막 답과 후속 턴이 생길 수 있다는 안내를 출력한다. 그 전에 창이 닫히거나 연결이 끊기면 기록된 답을 바로 돌려준다. 대기 시간은 `--timeout`에 포함되며, `wait`를 다시 실행해도 10초를 새로 세지 않는다.

## Codex 질문 대기

Codex의 완료는 `agent-turn-complete` 알림으로, 승인과 질문은 TUI 화면으로 감지한다.

`? N question`과 `? N questions`의 양의 정수 개수를 읽고, `Queued follow-up inputs` 제목과 `to answer` 안내를 함께 확인한다. 펼친 편집기는 진행 표시·제출 단축키 안내와 질문·선택지를 읽는다. 진행 표시가 없는 단일 질문도 제출·건너뛰기·메인 입력 이동 안내로 감지한다. ANSI 색상과 테두리를 제거하고 2초 간격으로 같은 요청을 확인한 뒤 알린다. 질문에는 현재 보이는 pane만 사용해 과거 스크롤 기록의 질문 표시를 제외한다.

`wait`·`run`은 질문 대기를 감지하면 종료코드 11과 다음 형식으로 출력한다.

```text
질문 대기: cx-dev
Which YAML field should be used?
1. name (Recommended)
2. title
3. Other
```

화면에 보이는 질문 본문·선택지는 모두 출력한다. 접힌 상태처럼 본문이 없으면 `질문 대기: cx-dev` 한 줄만 출력한다. Codex의 접힌 표시는 개수만 제공하고, 펼친 편집기는 한 번에 한 질문을 보여 주므로 화면 밖 질문 전체를 자동으로 추출할 수는 없다.

알림 여부는 상태 파일에 저장한다. 다시 `wait`하면 이미 알린 질문 집합은 출력하지 않고, 그 집합이 대기 중인 동안 시간 제한을 멈춘다. 질문 개수가 늘어나면 새 집합으로 다시 알린다. 펼치기·질문 간 이동·선택 커서 이동은 같은 집합으로 처리하고, 새로 보인 질문은 저장된 본문에 합친다. 같은 개수라도 이미 보았던 질문의 본문·선택지가 바뀌면 다시 알린다. 접힌 채 개수가 같은 질문들이 교체되는 경우에는 화면만으로 구별할 수 없다. 승인 대기의 종료코드 10과 시간 제한 정지도 유지한다.

## 답변

대화에 후속 설명을 보낼 때는 `cx send dev answer.md`를 쓴다. 이 글에도 새 작업 번호가 붙는다. 승인과 질문에는 해당 창에서 답한다.

질문에 직접 답하려면 해당 Codex 창에서 `to answer` 옆 단축키를 누른다. 기본값은 `⇧←`다. 펼친 편집기에서 선택하거나 답을 입력하고 화면의 제출 안내를 따른다. 이 경로는 [Codex 0.166.0 질문 표시 소스](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/tui/src/bottom_pane/questions.rs)와 [질문 입력 처리 소스](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/tui/src/bottom_pane/async_questions/input.rs)를 기준으로 설명한다. 실제 tmux·Codex에서의 답변 전달은 검증하지 않았으며, `cx`에는 직접 선택지를 보내는 명령을 두지 않는다. TUI 문자열이 다른 Codex 버전이나 사용자 키 설정에서는 감지가 달라질 수 있다.

## 종료코드

| 코드 | 의미 |
| --- | --- |
| `0` | 명령 성공. `wait`·`run`에서는 작업 완료 보고. |
| `3` | 창·pane이 없거나 종료됨, 상태 기록 없음·삭제됨, pane 입력 실패. |
| `4` | yo가 턴 실패·중단, 입력 거절 또는 세션 중단을 알림. 창이 이미 닫혔어도 기록된 결과를 먼저 확인한다. |
| `10` | 새 승인 대기 알림. |
| `11` | 새 질문 대기 알림. |
| `124` | 활성 대기 시간 초과. 이미 알린 승인·질문의 대기 시간은 제외한다. |

일반 실행 오류는 1, 인자 오류는 2, 키보드 중단은 130을 사용할 수 있다.

## 시험

저장소 루트에서 표준 라이브러리 unittest를 실행한다.

```sh
python3 -B -m unittest discover -s tools -p 'test_*.py' -v
```

화면 문자열과 yo 알림 JSON, 임시 상태 파일, 가상 시계로 작업 결과·대기·중복 억제·시간 제한·기록 정리를 검사한다. tmux가 있으면 별도 서버와 임시 홈에서 가짜 `codex`와 `yo`를 열어 실행 인자, 결과 수신과 창 정리를 확인한다. 가짜 yo가 받은 첫 작업과 후속 작업의 본문과 끝 줄바꿈도 확인한다. 이 시험은 실제 모델을 호출하거나 앱의 질문 편집기에 답을 제출하지 않는다.
