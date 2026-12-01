# cx

`cx`는 현재 tmux 세션에 `cx-<이름>` Codex 창을 열고, 작업 파일을 전달하며 완료·승인 대기·질문 대기를 감지하는 Python CLI다. 완료는 Codex의 `agent-turn-complete` notify를, 승인과 질문은 TUI 화면 문자열을 사용한다.

## 설치

Python 3.11 이상, tmux, PATH에 있는 `codex`가 필요하다. 아래 `<repo>`를 이 저장소의 절대 경로로 바꾼다.

```sh
mkdir -p ~/.claude/bin
ln -s <repo>/tools/cx ~/.claude/bin/cx
```

`~/.claude/bin`을 PATH에 포함하고 tmux 안에서 실행한다. `cx start`는 해당 Codex 프로세스에만 notify 설정을 넘기며 기존 notify 명령도 연결한다. 전역 Codex 설정 파일은 수정하지 않는다.

## 명령

| 명령 | 동작 |
| --- | --- |
| `cx start 이름 [옵션] [-- Codex 옵션]` | 백그라운드 tmux 창을 연다. `--cd DIR`, `--task FILE\|-`, `--model M`, `--effort E`, `--tier T`를 받는다. |
| `cx send 이름 [FILE\|-]` | 작업 파일을 저장하고 그 파일을 읽으라는 후속 입력을 보낸다. 파일 생략 또는 `-`는 stdin이다. |
| `cx run 이름 [FILE\|-] [--timeout 초]` | 작업 전달 후 그 작업의 완료·승인·질문을 기다린다. |
| `cx wait 이름... [--timeout 초]` | 각 창의 마지막 작업을 기다리고 먼저 감지한 완료·승인·질문 하나를 출력한다. 모두 이미 완료됐다면 각 보고를 출력한다. |
| `cx wait 이름 NNN [--timeout 초]` | 특정 작업 번호를 기다린다. 번호는 이름 하나일 때만 지정한다. |
| `cx peek 이름 [-n 줄수]` | 화면 끝부분을 출력한다. 기본값은 40줄이다. |
| `cx ls` | 창별 pane, 보낸 작업 수, 완료 알림 수, 생존 여부, 작업·승인·질문 상태를 출력한다. |
| `cx ls --all` | 닫힌 창을 포함한 기록과 주인 세션 상태를 출력한다. 이 목록에는 작업·질문 상태 열이 없다. |
| `cx reset-thread 이름` | 잘못 기록된 완료 알림의 thread ID 연결을 초기화한다. |
| `cx stop 이름 [--purge]` | 창을 닫는다. `--purge`는 해당 이름의 기록도 삭제한다. |
| `cx prune [--yes]` | 주인 세션이 끝나고 창도 닫힌 기록을 미리 보여 준다. `--yes`는 후보 기록을 삭제한다. |
| `cx notify JSON` | 완료 알림 수신용 내부 명령이다. |
| `cx --help` | 옵션과 종료코드를 출력한다. 각 명령의 `--help`도 사용할 수 있다. |

```sh
cx start dev --cd /path/to/project --task task.md
cx run dev next.md --timeout 600
cx wait dev review --timeout 600
cx peek dev -n 80
```

`wait`와 `run`의 시간 제한 기본값은 3600초다. 상태와 작업·완료 기록은 `${XDG_STATE_HOME:-~/.local/state}/cx/<tmux 세션 또는 그룹>/<이름>/`에 보관한다.

## 질문 대기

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

대화에 후속 설명을 보내는 명령은 `cx send dev answer.md`다. 이 명령이 입력하는 내용은 `[cx:NNN]` 작업 파일 참조이며, 파일 내용이나 선택지 번호를 직접 입력하지 않는다. 따라서 질문 전용 편집기의 응답 제출을 대신한다고 간주하면 안 된다.

질문에 직접 답하려면 해당 Codex 창에서 `to answer` 옆 단축키를 누른다. 기본값은 `⇧←`다. 펼친 편집기에서 선택하거나 답을 입력하고 화면의 제출 안내를 따른다. 이 경로는 [Codex 0.166.0 질문 표시 소스](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/tui/src/bottom_pane/questions.rs)와 [질문 입력 처리 소스](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/tui/src/bottom_pane/async_questions/input.rs)를 기준으로 설명한다. 실제 tmux·Codex에서의 답변 전달은 검증하지 않았으며, `cx`에는 직접 선택지를 보내는 명령을 두지 않는다. TUI 문자열이 다른 Codex 버전이나 사용자 키 설정에서는 감지가 달라질 수 있다.

## 종료코드

| 코드 | 의미 |
| --- | --- |
| `0` | 명령 성공. `wait`·`run`에서는 작업 완료 보고. |
| `3` | 창·pane이 없거나 종료됨, 상태 기록 없음·삭제됨, pane 입력 실패. |
| `10` | 새 승인 대기 알림. |
| `11` | 새 질문 대기 알림. |
| `124` | 활성 대기 시간 초과. 이미 알린 승인·질문의 대기 시간은 제외한다. |

일반 실행 오류는 1, 인자 오류는 2, 키보드 중단은 130을 사용할 수 있다.

## 시험

저장소 루트에서 표준 라이브러리 unittest를 실행한다.

```sh
python3 -B -m unittest discover -s tools -p 'test_*.py' -v
```

화면 문자열 fixture와 임시 상태 파일, 가상 시계로 감지·중복 억제·개수 증가·시간 제한·출력·기존 승인 처리를 검사한다. tmux와 Codex 프로세스는 실행하지 않는다. `send` 시험은 작업 파일 참조와 Enter 전달까지 확인하며, 실제 TUI에서 질문이 해결되는지는 검증하지 않는다.
