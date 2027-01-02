# DESIGN.md — 화면 설계 안내

GUI(`vts_auto_gui.py`, `wizard.py`, `editor.py`, `gui_common.py`)를 바꿀 때 먼저 읽어요.
저장소 전체 안내는 CLAUDE.md에 있어요.

## 1. 원칙
- **쓰는 사람은 VTuber예요.** 개발자 용어 대신 "무엇을 하면 되는지"를 먼저 보여 줘요.
  - 좋음: "VTS에서 Allow를 눌러 주세요" / 피함: "인증 토큰 요청 중"
- **방송 중에는 최소한만 보여 줘요.** 지금 켜진 표정, 멈춤, 모두 끄기, ★ 표시만 있으면 돼요.
- **기술적인 내용은 접어 둬요.** 퍼센트 표, 감지 숫자, config.json, 로그는 "고급"이나 "자세히 보기" 안에 넣어요.
- **빈 화면 대신 다음에 할 일을 보여 줘요.** 예: "녹화가 아직 없어요 → [녹화하러 가기]"
- **되돌릴 수 없는 일은 먼저 물어봐요.** 녹화 데이터 삭제, 이름 바꾸기 등이 해당돼요. 그 밖의 일은 묻지 않고 바로 해요.

## 2. 색과 테마
색은 모두 [gui_theme.py](gui_theme.py)에 있어요. 테마는 "윈도우 설정 따르기 / 밝게 / 어둡게" 세 가지이고,
config의 `ui.theme`(system / light / dark)에 저장돼요. 어둡게는 Fusion 스타일, 밝게는 윈도우 기본 스타일로 그려요.

**규칙:** GUI 파일에 `"#2e9e5b"` 같은 색이나 `setStyleSheet(`를 직접 쓰지 않아요. `tests/test_theme.py`가 검사해요.

| 이름 | 쓰는 곳 |
|---|---|
| `text` | 기본 글자 (보통은 tone 없이 두면 돼요) |
| `strong` | 조금 진한 본문, 라벨 이름, 링크처럼 보이는 상태 칩 글자 |
| `body` | 설명 문단 |
| `muted` | 짧은 도움말 (`note()` 기본값) |
| `faint` | 아주 옅은 정보 (버전, "확인 중…", 건너뜀) |
| `ok` | 잘 됐어요 (연결됨, 학습됨, 녹화 충분) |
| `warn` | 확인이 필요해요 (다시 학습 필요, 저장 안 한 변경, 수동 조작 양보 중) |
| `bad` | 안 돼요 (연결 실패, 학습 안 됨, 잘못된 입력) |
| `accent` | 지금 진행 중인 것, 강조 버튼 (대기 중, 카운트다운, 현재 단계) |
| `rec` | 녹화 중 (● REC 배지, "● 녹화 중") |
| `card`, `card_soft`, `card_border` | 카드 배경·테두리 |
| `ok_bg`, `bad_bg`, `focus_bg` | 표 칸 배경, 잘못된 입력칸, 단축키 입력 중 |
| `bar`, `bar_active`, `bar_driver`, `bar_block`, `bar_param`, `bar_mid`, `threshold`, `track` | 실행 탭 막대 |
| `preview`, `preview_text` | 카메라 미리보기 배경 |
| `glyph_line`, `glyph_point`, `glyph_dim` | VTS·VBridger 입력의 얼굴 스켈레톤: 선 / 움직이는 점 / 얼굴이 안 보일 때. `apply()`가 `vface.inputs.glyph.set_colors`로 넘겨요 (배경은 `preview`) |

**쓰는 방법**
```python
import gui_theme as theme
theme.set_tone(label, "muted")            # 위젯 글자 색 (테마를 바꾸면 따라 바뀜)
theme.set_tone(label, "")                 # 기본 글자 색으로
theme.set_flag(line_edit, "invalid", True)  # QSS 표시 (invalid, capturing)
theme.span("저장했어요", "ok", bold=True)   # 서식 문구 안의 색
theme.qc("bar")                           # QPainter로 직접 그릴 때 QColor
```
- 서식 문구(`<span style=…>`)는 만들 때의 색으로 굳어요. 오래 남는 문구는 `theme.notifier.changed`에 연결해서 다시 만들어요
  (예: 메인 창 `_theme_changed` → 상태 칩).
- 새 색이 필요하면 `PALETTES`의 light와 dark에 **둘 다** 넣어요. 어두운 배경에서는 같은 색이 너무 어둡거나 탁해 보이지 않는지 확인해요.
- 상태는 색만으로 구분하지 않아요. ✓ / ! / ● / ○ 같은 기호나 글자를 같이 붙여요.

## 3. 글자 (UI 문구)
- **쉬운 한국어 해요체**예요. 로그, 오류, 툴팁도 마찬가지예요.
- **버튼은 할 일로 써요:** "녹화 시작", "학습하기 →", "VTS에서 표정 목록 불러오기". "확인"이나 "실행"처럼 막연한 말은 피해요.
  - 다음 단계로 넘어가는 버튼에는 `→`를 붙여요. 켜고 끄는 버튼은 상태에 따라 글자를 바꿔요 ("입력 켜기" ↔ "입력 끄기", "▶ 시작" ↔ "■ 정지").
  - 기호: ▶ 실행, ● 녹화, ■ 정지, ★ 표시, ⏸ 일시정지, ✋ 수동 조작 양보
- **버튼 이름을 문장에서 부를 때는 대괄호**로 써요: "[저장]을 누르세요", "[설정] → 고급".
- **안내문은 한두 문장**으로 써요. 길어지면 핵심만 남기고 나머지는 툴팁으로 옮겨요.
- **오류는 "무슨 일 + 어떻게 하면 되는지"로 써요.** `gui_common.FRIENDLY`에 (찾을 글자, 제목, 할 일)로 추가하고,
  창에는 [문제 보고용 정보 복사] 버튼이 붙어요.
- **용어는 하나로 맞춰요**

| 쓰는 말 | 피하는 말 |
|---|---|
| 표정 | 레이블, label (화면에서) |
| 녹화 / 학습 | 수집, 훈련, train |
| 켜지는 기준 / 꺼지는 기준 | threshold |
| 꼬리·귀 움직임, 파라미터 | motion |
| 방송 녹화 / 방송 후보 | stream log, mining |
| 수동 조작 양보 | manual guard |
| 연습 (VTS 표정은 안 바뀜) / 실제로 실행 | 테스트, dry run |
| 입력 (VTube Studio 트래킹 / VBridger) | source |

## 4. 구성 요소
| 요소 | 어디 | 언제 |
|---|---|---|
| `note(text, tone="muted")` | gui_common | 입력칸 아래·묶음 안의 짧은 도움말 |
| `para(text, tone)` | wizard, editor | 서식이 들어간 설명 문단 (`<b>`, 줄바꿈) |
| `big(text, size)` | wizard | 마법사 페이지 제목, 카운트다운 |
| `card(w, soft=False)` | wizard | 묶어서 보여 줄 정보, 고르는 선택지 (soft = 덜 중요한 선택지) |
| `hline()` | gui_common | 같은 화면 안에서 구역 나누기 |
| `QGroupBox("…")` | 메인 창 | 설정 탭·학습 탭의 묶음 |
| 강조 버튼 `setProperty("primary", True)` | 어디서나 | 한 화면에 하나만: 가장 권하는 다음 행동. 상태에 따라 옮겨 다니면 `theme.set_flag(b, "primary", …)` ([▶ 시작] ↔ [학습 시작] ↔ [실제로 실행하기 →]) |
| 상태 칩 (`_render_chips`) | 메인 창 위 | VTS 연결, 학습 상태, 입력. 누르면 자세한 안내 |
| 다음 할 일 줄 (`_data_step` → `_render_next`) | 메인 창 위 (`nextbar`) | 지금 할 일 하나 + 바로 가는 링크 (실행 중에는 '지금:' + 상태). 순서: 실행 중 → VTS 꺼짐(학습 빼고) → 표정 없음 → 녹화 부족 → 학습 필요 → 준비됨. VBridger 녹화를 따로 둔 상태면(`core.rerecord_reason`) '녹화 부족' 대신 왜 다시 녹화하는지 알려요. 0.9.8까지의 녹화를 따로 뒀을 때는 예전 모델을 쓸 수 있으니 실행 탭에서 '준비가 안 됐어요'라고 하지 않아요 |
| **[▶ 시작] / [■ 정지]** (`btn_run`, `_render_run_btn`) | 다음 할 일 줄 오른쪽 | 방송할 때마다 쓰는 버튼이라 어느 탭에서든 같은 자리에 하나만 둬요 (실행 탭에 또 두지 않아요). 학습한 모델이 없으면 꺼 두고, '연습'이 켜져 있으면 [▶ 연습 시작]. 시작하면 실행 탭으로 옮기고, 정지는 그 탭 그대로 (`run_clicked`). 작은 창·트레이는 `toggle_run`을 불러요 |
| 안내 카드 (`guide`, `_render_guide`) | 실행 탭 | 연습 중: 표정이 하나라도 켜지면 "잘 인식돼요! 이제 실제로 켜 볼까요?" + 켜진/안 켜진 표정 + [실제로 실행하기 →](`run_real`: 연습을 끄고 바로 시작). 연습을 멈춰도 남아요. 실제 실행 중: 방송하는 동안 켜 두라는 안내 |
| 녹화 화면의 까닭 안내 (`RecordPage._recount`) | 녹화·마법사 | 입력을 켜면서 녹화 파일이 바뀌었을 때(VBridger 설정) 목록을 다시 세고, 안내문 카드 맨 위에 까닭을 굵게 한 번 보여 줘요. 새로 녹화해야 하면 `warn`, 예전 녹화를 다시 불러왔으면 `ok` |
| 얼굴 없음 안내 (스냅샷의 `why`) | 녹화·마법사, 실행, 방송 녹화 | 까닭을 알 때(VBridger에서 값이 안 옴 / 그대로임) 보여 줘요. 녹화 화면은 까닭과 할 일을 모두, 실행·방송 녹화의 상태 줄은 첫 문장만 "얼굴 없음 (…)"으로 (할 일은 아래 로그 줄에 나와요). 까닭을 모르면 "화면 정면을 봐 주세요" |
| `Segments(guard)` | gui_common | 탭 안의 작은 탭 (녹화·학습, 방송 녹화·후보). guard가 False면 못 옮겨요 |
| 로그 줄 (`show_log`) | 메인 창 아래 | 평소에는 마지막 한 줄만. [로그 보기 ▴]로 펼치고, `[오류]` 로그나 오류 알림 때 자동으로 펼쳐요 |
| 실행 옵션 | 실행 탭 | 버튼 `btn_pause`(일시정지 ↔ 다시 시작) · `btn_release` · `btn_mark`(방송도 녹화 중에만). 체크 `chk_triggers`(표정 켜고 끄기: 실행 중에도 바뀌고 `triggers_enabled`에 바로 저장, 단축키로 바꾼 건 이번 실행만), `chk_log`·`chk_dry`(시작 전에만). 같은 일을 하는 옵션을 두 군데 두지 않아요 |
| `BarList` | 실행 탭 | 표정 확률(빨간 선 = 켜지는 기준), 파라미터 값 |
| `Preview` + 배지 | 실행·녹화 | 카메라 화면. 배지: REC(rec), MANUAL(warn), NO FACE(faint) |
| 얼굴 스켈레톤 (`vface/inputs/glyph.py`) | 실행·녹화 미리보기, 방송 썸네일 | VTS·VBridger 입력일 때 카메라 대신 나오는 그림. 캐릭터가 아니라 값 확인용이라 선(윤곽·눈·눈썹·코·입)과 점(눈동자·눈썹 끝·입꼬리)만 그려요. 모양은 `face_shapes`(숫자), 그리기는 `draw_face_glyph` |
| 작은 창 `MiniWindow` / 트레이 `Tray` (`gui_mini.py`) | 실행 중 | **기본 꺼짐** (설정 → 화면, `ui.mini_window` / `ui.tray`). 작은 창은 실행을 시작할 때 항상 위로 떠요. 둘 다 `_extras_state`로 실행 상태를 받고, 버튼은 메인 창의 `toggle_run` · `worker.command` · `show_main`을 불러요. 작은 창은 글이 두 줄이 되면 그만큼 높아져요 (다시 줄이지는 않아요). 트레이를 켜도 창을 닫으면 끝나요 (트레이로 숨지 않아요) |
| `MotionCard` | 표정·움직임 탭 | 꼬리·귀 움직임 하나 (objectName `mcard`) |
| `KeyCaptureEdit` | 설정 탭 | 단축키 입력 |
| 학습 판정 `judge_row(row)` | gui_common | 검증 결과 한 줄 → 좋아요(✓, ok) / 괜찮아요(!, warn) / 더 녹화해 주세요(✗, bad) / 점수 없음. 마법사와 메인 창이 같이 써요. 기준은 `GOOD`(잡아냄 90%↑, 잘못 켜짐 5%↓), `FAIR`(75%↑, 12%↓) |
| 빈 화면 안내 | 실행 탭 `lbl_run_hint`, 학습 화면 `lbl_train_head/sub`, 방송 후보 `lbl_mine_empty`, `BarList.empty_text` | 비어 있으면 "(없음)" 대신 무엇을 하면 되는지 + 바로 가는 링크 (`_next_clicked`의 키: editor/record/train/run/real/vts) |

- 큰 행동 버튼은 높이 34~44px(`setMinimumHeight`)로 맞춰요. 보조 버튼은 기본 높이를 써요.
- 오래 걸리는 일(학습, 후보 찾기, 연결)은 `TaskWorker`로 돌리고, 도는 동안 버튼을 끄고 진행 중이라는 문구를 보여 줘요.

## 5. 배치와 동작
- **탭 순서:** ① 표정·움직임 → ② 녹화·학습([① 표정 녹화] [② 학습]) → ③ ▶ 실행 → 방송 녹화·후보([● 방송 녹화] [후보 찾기]) → 설정.
  쓰는 순서대로 번호를 붙였어요. 방송 탭과 설정은 필요할 때만 쓰는 곳이라 번호가 없어요.
- **켤 때 열리는 탭 (`start_tab`):** 다음 할 일이 있는 탭(표정 없음 → ①, 녹화 부족 → ②의 표정 녹화, 학습 필요 → ②의 학습).
  준비가 다 됐으면 ③ 실행 탭이에요.
- 탭이나 작은 탭을 옮길 때는 번호(`setCurrentIndex(0)`)가 아니라 위젯(`setCurrentWidget(self.tab_run)`, `show_train()`)으로 옮겨요.
- **테스트가 위젯 속성 이름으로 찾아요.** `w.tabs`, `w.tab_rec`, `w.tab_mine`, `w.tab_settings`, `w.editor`, `w.chk_dry`, `w.chk_log`,
  `w.sld_sens`, `w.logbox`, `w.lbl_info`, `w.run_status`, `w.btn_adv` 같은 이름이에요. 탭 위치는 바꿔도 되지만 이름은 지켜요.
  (`w.tab_train`은 이제 녹화·학습 탭 안의 [② 학습] 화면, `w.tab_mine`은 방송 녹화·후보 탭 전체예요. `w.rec_seg`, `w.stream_seg`가 작은 탭이에요.)
- **저장:** 설정 탭(화면 테마 포함)은 **바꾸면 바로 저장**해요 (0.5초 기다렸다가 한 번, `_settings_changed` → `save_settings`).
  - 값을 화면에 채우는 동안(`reload_config`)은 저장하지 않아요 (`_settings_loading`).
  - 실행·녹화·학습 중에는 미뤘다가 멈추면 저장해요 (`_settings_blocked`, `_flush_settings`). 입력 방식이 바뀌면 데이터 폴더가 바뀌기 때문이에요.
  - 잘못된 값은 알림창 대신 탭 안의 `lbl_settings_state`에 빨간 글자로 알려요.
  - 표정·움직임 탭은 여러 칸을 같이 고치는 편집이라 [저장] 버튼을 그대로 두고, 저장하지 않고 떠나면 물어봐요. config.json 직접 편집도 [검사 후 저장]이에요.
- **녹화나 실행 중에는** 다른 일을 막고, 무엇을 먼저 멈추면 되는지 알려 줘요 (`MainWindow.busy`).
- 창 기본 크기는 1180×800이에요. 더 작은 화면에서도 잘리지 않는지 확인해요.

## 6. UI 업데이트 계획
| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | 테마 기반: `gui_theme.py`, 직접 적은 색 정리, 밝게/어둡게/윈도우 설정 따르기 | ✓ 완료 |
| 2 | 메인 창 구조: 탭 순서 변경, 녹화·학습 합치기, 방송 녹화를 방송 후보와 합치기, 로그 창 접기(오류 때 펼침), "다음 할 일" 안내 줄 (0.9.8-beta) | ✓ 완료 |
| 3 | 방송용 작은 창: 항상 위 미니 창, 트레이(시작·멈춤). **둘 다 기본 꺼짐** (방송 캡처와 꼬일 수 있어요). 실행 옵션 정리: 표정 on/off를 실행 탭 체크 하나로 | ✓ 완료 |
| 4 | 문구·결과: 학습 결과를 "좋아요 / 괜찮아요 / 더 녹화해 주세요"로, 설정 바로 저장, 빈 화면 안내 (0.9.9-beta) | ✓ 완료 |
| 5 | 베타 테스터 의견: 연습 → 실제 실행 이어 주기, 방송 중 안내, 어느 탭에서든 [시작/정지] (0.9.10-beta) | ✓ 완료 |
| 6 | (선택) 방송 후보: 다운로드 폴더의 review.json 자동 찾기 | 할 일 |

- 단계마다 PR 하나로 나눠요. 화면이 눈에 띄게 바뀌는 단계(2단계부터)에서는 버전(`vface/paths.py`의 APP_VERSION)과 README 변경 기록을 같이 올려요.
- 남은 일: 창 제목 표시줄은 아직 어두운 테마를 따라가지 않아요. 잠깐 뜨는 안내 문구는 테마를 바꿔도 다음에 바뀔 때까지 예전 색이에요.

## 7. 확인 방법
- 화면을 바꾸면 이 테스트를 돌려요: `test_gui`, `test_wizard`, `test_wizard_main`, `test_editor`, `test_status`, `test_shutdown`,
  `test_early_log`, `test_theme`, `test_layout`, `test_friendly`, `test_practice`, `test_glyph`, `test_mini` (순서는 tests/README.md).
- 새 파일을 GUI에 추가하면 `tests/test_shutdown.py`의 복사 목록에도 넣어요.
- 스크린샷을 밝게와 어둡게로 둘 다 확인해요. `test_theme`이 `임시폴더/app_theme/theme_*.png`에, `test_layout`이 `임시폴더/app_layout/layout_*.png`에 저장해요.
- offscreen 화면에는 한글 글꼴이 없어서 글자가 네모로 보여요. 글자 잘림과 줄바꿈은 실제 윈도우에서 확인하거나,
  CI(build-windows) GUI 스모크 스크린샷으로 확인해요.
