# CLAUDE.md — Vface-auto (VTS Auto Expression)

Claude Code가 이 저장소에서 작업할 때 읽는 안내예요. claude.ai 대화에서 만든 내용을 이어받기 위한 정리입니다.

## 무엇인가
VTube Studio(VTS)용 도구. 사용자의 얼굴 입력을 학습해서 VTS 표정/핫키 on/off와 꼬리·귀 같은 파라미터를
버튼 대신 자동으로 움직여요. 개발자는 방송인이 아니라서 테스터(버튼 대신 자동화가 필요한 VTuber)에게
`0.9.x-beta`로 배포하고 피드백을 받는 중이에요. 저장소 이름: Vface-auto. 현재 버전: **0.9.10-beta** (`vface/paths.py`의 APP_VERSION, README 변경 기록과 같이 올려요).

## 사용자와 말하는 방식
- 사용자는 한국어로 대화해요. 답변, UI 문구, 로그, 주석, 문서는 모두 **쉬운 한국어 해요체**로.
- UI 문구는 VTuber가 이해할 말로 (기술 용어 대신 "무엇을 하면 되는지").
- 커밋/태그/릴리즈는 사용자가 요청할 때만.

## 구조
```
vts_auto_gui.py   GUI (PySide6, exe: VTSAutoExpression.exe)
wizard.py         처음 설정 마법사 (연결 → 입력 방식 → 표정 고르기 → 녹화 → 학습)
editor.py         표정·움직임 탭
gui_common.py     작업 스레드, 스레드 등록부(종료 시 정리), 쉬운 오류 문구(FRIENDLY), 단축키 입력칸
gui_mini.py       방송용 작은 창(항상 위)·트레이. 방송 캡처와 꼬일 수 있어서 기본 꺼짐 (config의 ui.mini_window / ui.tray)
gui_theme.py      화면 색·스타일 (밝게/어둡게/윈도우 설정 따르기, config의 ui.theme). GUI 색은 여기에만 적어요
vts_auto_expr.py  CLI (exe: vts_auto_cli.exe): record/train/run/stream-record/mine/list/selftest/gui
vts_core.py       코어 입구(80줄). vface의 모든 것을 다시 내보냄. 바뀌는 값(SOURCE, *_PATH, SOURCE_FACTORY)은
                  _Core 모듈 클래스가 vface.paths / vface.inputs로 읽기·쓰기를 넘겨요
vface/            코어 (기능별): paths, logs, config, features, vts_api, vts_check, inputs/{webcam,vts,vbridger,glyph},
                  samples, training, triggers, motions, actions, hotkeys, streams, sessions, mining, diagnostics,
                  winlibs (윈도우 exe 시작 시 Qt보다 먼저 scikit-learn DLL(vcomp140 등)을 올려 둠 — GUI·CLI 입구 맨 앞에서 불러요)
review_template.html  방송 후보 검토 페이지
packaging/        vts_auto.spec (PyInstaller onedir, GUI+CLI), build_windows.bat
.github/workflows/build-windows.yml  태그 v* 또는 수동 실행 → selftest → GUI 스모크(스크린샷) → 아티팩트 → check-download(올린 것을 다시 받아 점검).
                  upload-artifact는 점(.) 폴더를 기본으로 빼요 → include-hidden-files를 지우면 sklearn/.libs가 빠져 학습이 안 돼요
tests/            가짜 입력 + 가짜 VTS 서버(mock_vts.py)로 돌리는 테스트 (tests/README.md에 순서)
```
**규칙:** vface 안에서는 바뀌는 값을 `from .paths import SOURCE`처럼 복사해 오지 말고 `paths.SOURCE`로 읽어요.
**규칙:** 화면(GUI)을 바꿀 때는 먼저 **[DESIGN.md](DESIGN.md)** 를 읽어요 (색·테마, 문구, 구성 요소, UI 업데이트 계획).
GUI에서 색을 `"#2e9e5b"`나 `setStyleSheet`로 직접 쓰지 말고 `gui_theme`의 이름을 써요. test_theme이 검사해요.

## 핵심 설계
- 입력: `vts`(VTS 기본 입력 약 18개, 기본값) / `vbridger`(VTS 기본 얼굴 값 18개 + VBridger가 만든 커스텀 입력) /
  `webcam`(MediaPipe 블렌드셰이프 51개, UI에서 숨김 — config에서 source가 webcam일 때만 보임).
  입력별 데이터 폴더 `data/vts|vbridger|webcam/`.
- 특징: 0.5초(15프레임) 창의 평균+표준편차. 표정별 독립 확률(다중 출력 RandomForest). 말하면서 표정 짓기는
  말하기 샘플의 입 관련 값으로 합성(speech_indices; VBridger는 이름 키워드로).
- TriggerEngine: 그룹별 하나, 히스테리시스(on 0.75/off 0.45), hold, min_active, 수동 조작 시 그룹 양보(ManualGuard).
  on/off 기준·쿨다운은 표정(labels[])마다 따로 (없으면 detection 공통값). 시간 값은 모두 초 단위(hold_sec, window_sec,
  smoothing_sec) — 0.9.7 이전 프레임 값은 config.fill_defaults가 30fps 기준으로 바꿔요. 모델 v3(프레임 창)도 load_model이 이어서 써요.
- MotionEngine: wag/level, 드라이버 = 레이블 또는 `in:입력값`. 웹캠 전용 값(`bs:`/웹캠 이름)은 `adapt_motions`가
  VTS/VBridger 값으로 변환(BS_TO_VTS, VBridger는 BS_TO_VBRIDGER 범위).
- VBridger: 이름이 VTS 기본 입력과 같은 출력(웃음·눈·눈썹·고개)은 기본 입력에 바로 들어가고 나머지만 커스텀 입력이 돼요
  (VTS는 기본 입력 이름의 커스텀 입력을 거부) → 둘 다 읽어요. 기본 값은 원래 숫자, 커스텀 값은 Min~Max로 0~1 정규화.
  addedBy에 "vbridger"가 든 커스텀 입력 우선(없으면 다른 플러그인 + 경고), 자기 파라미터·마이크·손 값 제외,
  VTS 얼굴 인식은 VTS 자체 카메라일 수 있어서 안 쓰고 값 움직임으로 얼굴 판단(1초). VBridger가 만든 커스텀 값이 모두 기본값이면
  안 보내는 중(is_sending)이라, 기본 값이 움직여도 얼굴 없음(VTS 카메라의 얼굴로 배우면 안 돼요). 까닭은 src.why → 세션 스냅샷의 why → 화면.
  커스텀 이름은 VBridger를 꺼도 VTS에 남아요 → 마법사의 '연결됨'은 이름(vbridger_found)이 아니라 값(vbridger_sending)으로 봐요.
  문제 보고 정보에 INPUT_SNAPSHOT(얼굴 값·출력 목록·원래 값·범위) 포함.
  0.9.8까지의 녹화(커스텀 값만 있음)는 use_source가 samples_old.csv로 따로 두고 다시 녹화하게 안내, 모델은 계속 사용.
  커스텀 이름이 절반 이상 없으면 VBridger 설정이 바뀐 것(NamesChanged): 실행·방송 녹화는 멈추고 안내, 표정 녹화는 open_to_record가
  예전 녹화를 samples_old….csv로 따로 두고(지우지 않음) 새로 시작, 설정을 되돌리면 그 녹화를 다시 써요.
  VBridger는 연결할 때마다 커스텀 입력을 지우고 1초쯤 뒤 다시 만들어요 → 값이 없다고 바로 판단하지 않고 기다려요(SETTLE_SEC, RECONNECT_SEC).
- VTS 연결(vts_api.poll_events)은 기다리면 안 돼요: ping 같은 제어 신호도 recv_data(control_frame=True)로 받아 바로 돌아와요
  (그냥 recv()는 다음 메시지까지 최대 10초 막혀서 감지가 멈춰요. test_vts_ping이 검사).
- VTS 플러그인 이름·개발자 이름은 3~32자(plugin_ids가 보정). 기본 개발자 이름 "Vface-auto".
- 방송 후보 찾기(mining): 끊김 앞뒤·값 멈춘 구간 버리기 → 시간 창 특징 → 에피소드(w/2 지연 보정, 최대 길이) → 후보 +
  새 패턴(머리 값 제외, 머리 크게 움직인 구간·방송의 '평소 얼굴' 제외, 새로움 기준은 녹화를 구간 단위로 떼어 잼) →
  HDBSCAN → 순서(여러 방송 → 1시간당 횟수 상한) → HTML 검토 → review.json → apply.

## 테스트
```
QT_QPA_PLATFORM=offscreen python tests/<이름>.py     # 순서와 목록은 tests/README.md
xvfb-run -a python tests/test_hotkeys.py              # 리눅스
```
기능을 바꾸면 관련 테스트를 추가하고 전체를 돌려요. 가짜 VTS는 실제 VTS 규칙(인증 이름 3~32자 등)을 흉내 내야 해요.
윈도우 전용 문제(cp1252 콘솔, 종료 시 QThread)는 test_encoding, test_shutdown이 잡아요.

## 아직 확인 못 한 것 (실제 VBridger로 확인 필요)
- 웹캠 전용 값 → VTS/VBridger 변환 범위(특히 눈 크게 뜨기 → EyeOpen)가 실제로 맞는지
- 얼굴을 놓쳤을 때 VBridger 값이 멈추는지, 커스텀 값 VBridgerFaceFound가 0이 되는지 (맞으면 얼굴 판단에 쓸 수 있어요)
- 확인한 것(2026-12): 플러그인 이름은 "VBridger", 기본 설정은 커스텀 입력 15개(tests/test_vbridger.py의 VB), 얼굴 값은 VTS 기본 입력으로 들어옴,
  연결할 때마다 커스텀 입력을 지웠다 다시 만듦(실행 기록), 얼굴이 있는 동안 커스텀 값은 0.1초 넘게 멈춘 적 없음(실제 녹화 1503줄).
  VBridger 설정을 바꿔 가며 녹화하기, VBridger를 끈 채 VTS 카메라만 켜기는 가짜 VTS로만 확인
사용자가 VBridger를 설치해서 **도움말 → 문제 보고용 정보 복사** 내용을 주면 이걸로 확인해요.

## 남은 제안 (사용자가 원하면)
- vts_auto_cli.exe를 더블클릭했을 때 안내 메시지
- 워크플로에서 태그 빌드를 릴리즈에 자동 첨부
- config.json(개발용)을 저장소에서 빼기 — 단, 테스트가 이 파일을 읽으므로 tests용 config로 옮긴 뒤에
