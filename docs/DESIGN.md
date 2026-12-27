# Vface-auto 설계서

> 대상 버전: **0.9.7-beta** (`vface/paths.py`의 `APP_VERSION`) · 모델 형식 버전 3 (`MODEL_VERSION`)
> 이 문서는 "왜 이렇게 만들었는지"와 "어디를 고치면 되는지"를 적어요. 사용법은 README.md, 테스터 안내는 TESTER_GUIDE.md를 봐요.

---

## 1. 목표와 범위

### 하려는 것
VTube Studio(VTS)를 쓰는 VTuber가 **버튼을 누르지 않아도** 얼굴만으로 표정·핫키를 켜고 끄고, 꼬리·귀 같은 파라미터를 움직이게 해요.

- 사용자가 자기 얼굴로 표정을 몇 초씩 녹화하면, 그 사람에게 맞춘 감지 모델을 학습해요.
- 방송 중에는 감지 결과로 VTS 표정(`.exp3.json`)·핫키를 켜고 끄고, 커스텀 파라미터에 값을 넣어요.
- 방송을 녹화해 두면, 놓친 표정이나 새 패턴을 찾아 검토한 뒤 학습 데이터에 더할 수 있어요.

### 하지 않는 것
- 얼굴 트래킹 자체는 하지 않아요. 기본은 **VTS가 이미 하고 있는 트래킹 값**을 받아 써요 (카메라 충돌 방지).
- VTS 모델 파일을 고치지 않아요. 파라미터 연결은 사용자가 VTS 모델 설정에서 해요.
- 여러 사람 공용 모델은 만들지 않아요. 모델은 항상 한 사람·한 입력 방식 전용이에요.

### 사용자
방송인이지만 개발자는 아니에요. 그래서 모든 화면 문구·오류는 **"무엇을 하면 되는지"를 쉬운 한국어 해요체**로 보여 줘요.

---

## 2. 전체 구조

```mermaid
flowchart TB
    subgraph UI["사용자 화면"]
        GUI["vts_auto_gui.py<br/>메인 창 (탭 5개)"]
        WIZ["wizard.py<br/>처음 설정 마법사"]
        ED["editor.py<br/>표정·움직임 탭"]
        GC["gui_common.py<br/>작업 스레드·위젯·쉬운 오류 문구"]
        CLI["vts_auto_expr.py<br/>명령줄 (record/train/run/…)"]
    end
    CORE["vts_core.py<br/>코어 입구 (다시 내보내기만)"]
    subgraph VF["vface/ 코어 패키지"]
        direction LR
        IN["inputs/<br/>vts · vbridger · webcam · glyph"]
        FE["features"] --> TR["training"]
        SE["sessions"] --> TG["triggers"] & MO["motions"] & AC["actions"]
        MI["mining"]
        API["vts_api · vts_check"]
        BASE["paths · config · logs · samples · streams · hotkeys · diagnostics · winlibs"]
    end
    GUI & WIZ & ED & CLI --> CORE --> VF
    GUI --- GC
    API <--> VTS[("VTube Studio<br/>ws://localhost:8001")]
    IN --> API
```

### 계층 규칙
| 계층 | 파일 | 규칙 |
|---|---|---|
| 화면 | `vts_auto_gui.py`, `wizard.py`, `editor.py`, `gui_common.py` | Qt만 여기서 써요. 코어는 항상 `import vts_core as core`로 불러요. |
| 명령줄 | `vts_auto_expr.py` | GUI와 **같은 세션 클래스**를 써요. 화면 대신 OpenCV 창·콘솔 출력. |
| 입구 | `vts_core.py` | 코드 없이 `vface`의 모든 것을 다시 내보내요(80줄). 예전 `vts_core` 하나짜리 시절 코드·테스트가 그대로 돌아가게 하려는 거예요. |
| 코어 | `vface/` | Qt를 모르면 안 돼요. 로그는 `logs.log()`, 사용자용 오류는 `AppError`로만 내보내요. |

### 바뀌는 값 다루기 (중요)
입력 방식에 따라 데이터 경로가 바뀌어요(`paths.use_source()`). 그래서:

- `vface` 안에서는 `from .paths import SOURCE`처럼 **복사해 오지 말고** `paths.SOURCE`로 읽어요.
- `vts_core`는 모듈 클래스를 `_Core`로 바꿔서, `core.SOURCE`·`core.CONFIG_PATH` 같은 바뀌는 값의 **읽기·쓰기를 `vface.paths`(또는 `vface.inputs`)로 넘겨요**. 테스트가 `core.CONFIG_PATH = ...`로 바꾸면 코어 전체가 그 값을 봐요.
- 대상: `SOURCE, SRC_DIR, DATA_PATH, MODEL_PATH, STREAMS_DIR, MINE_DIR, APPLIED_PATH, CONFIG_PATH, DATA_ROOT, TOKEN_PATH, FACE_MODEL_PATH, TEMPLATE_PATH`, `SOURCE_FACTORY`.

---

## 3. 모듈별 책임

| 모듈 | 하는 일 | 주요 이름 |
|---|---|---|
| `paths` | 버전, 앱 폴더(exe 옆 / 개발 중엔 저장소), 입력별 데이터 폴더 전환, 옛 폴더 구조 이전 | `use_source`, `migrate_layout` |
| `logs` | 로그(CLI는 print, GUI는 로그 창), 파일 로그, 예상치 못한 오류 기록, 콘솔 인코딩 | `log`, `AppError`, `enable_file_log`, `set_log_handler` |
| `config` | `config.json` 기본값·채우기·검증·저장, 플러그인 이름 보정 | `DEFAULT_CONFIG`, `load_config`, `plugin_ids` |
| `features` | 입력값 이름, 말할 때 움직이는 값, 시간 창 특징 | `window_features`, `OnlineWindow`, `speech_indices` |
| `inputs/` | 입력 소스 3종 + 미리보기 얼굴 그림 | `open_source`, `VTSSource`, `VBridgerSource`, `WebcamSource` |
| `samples` | 학습 데이터 `samples.csv` 읽기·세기·지우기·이름 바꾸기 | `load_segments`, `sample_counts` |
| `training` | 데이터셋(말하며 표정 합성 포함), 표정별 분류기, 검증 표, 모델 저장·불러오기 | `train_model`, `MultiDetector`, `load_model` |
| `triggers` | 확률 → 표정 on/off (그룹별 하나, 오발동 방지) | `TriggerEngine` |
| `actions` | on/off → VTS 명령, 사용자가 직접 바꾼 것 감지 | `ActionRunner`, `ManualGuard` |
| `motions` | 꼬리·귀 파라미터 연속 제어, 웹캠 전용 값 변환 | `MotionEngine`, `adapt_motions`, `validate_motions` |
| `sessions` | 녹화·방송 녹화·실행을 한 프레임씩 처리 | `RecordSession`, `StreamSession`, `LiveSession` |
| `streams` | 방송 녹화 저장(`frames.csv`·썸네일·`meta.json`) | `StreamLogger`, `list_sessions` |
| `mining` | 방송 녹화에서 후보·새 패턴 찾기 → 검토 페이지 → 반영 | `mine`, `apply_review` |
| `vts_api` | VTS 웹소켓 클라이언트(인증·요청·이벤트) | `VTSClient`, `vts_api_state` |
| `vts_check` | 마법사·편집 탭용 VTS 상태·목록 확인 | `check_vts`, `list_vts` |
| `hotkeys` | 전역 단축키(pynput, Stream Deck 입력 포함) | `GlobalHotkeys` |
| `diagnostics` | 문제 보고용 정보(버전·설정·입력 스냅샷·최근 로그) | `diagnostics` |
| `winlibs` | 윈도우 exe에서 scikit-learn DLL(vcomp140)을 먼저 올려 두기 | `preload` |
| `obs` | OBS 화면 받기(obs-websocket v5): 인증, 소스 목록, 스크린샷, 백그라운드 받기·간격 조절 | `OBSClient`, `OBSFrames`, `obs_check` |

---

## 4. 핵심 흐름

### 4.1 처음 설정 → 녹화 → 학습 → 실행

```mermaid
sequenceDiagram
    actor U as 사용자
    participant W as 마법사/GUI
    participant S as RecordSession
    participant T as train_model
    participant L as LiveSession
    participant V as VTube Studio
    U->>W: 연결 → 입력 방식 → 표정 고르기
    W->>V: 인증(플러그인 허용 팝업), 표정·핫키 목록
    U->>W: 표정마다 녹화
    W->>S: start(label) / stop
    S->>V: 트래킹 값 읽기 (30fps)
    S-->>S: samples.csv에 (label, segment, 값…) 추가
    W->>T: 학습
    T-->>T: 시간 창 특징 → 표정별 분류기 → 검증 표
    T-->>W: model.joblib 저장
    U->>W: 실행
    W->>L: step() 반복 (작업 스레드)
    L->>V: 입력 읽기
    L-->>L: 확률 → TriggerEngine / MotionEngine
    L->>V: 표정·핫키 on/off, 파라미터 주입
```

### 4.2 방송 녹화 → 후보 찾기 → 검토 → 반영

```mermaid
flowchart LR
    A["방송 녹화<br/>(StreamSession 또는<br/>실행 + 방송 녹화)"] --> B["streams/날짜/<br/>frames.csv · thumbs/"]
    B --> C["mine()<br/>에피소드 · 새 패턴"]
    C --> D["mine/review_*.html<br/>브라우저에서 ✓/✗"]
    D --> E["review.json"]
    E --> F["apply_review()<br/>samples.csv에 추가"]
    F --> G["다시 학습"]
```

---

## 5. 입력 소스

모든 입력은 같은 모양이에요.

```python
src = open_source(cfg, names)   # names: 학습 때 쓴 값 이름 (없으면 지금 보이는 값 전부)
src.names                       # 값 이름 목록 (순서 고정)
img, feat = src.read()          # img: 미리보기(BGR), feat: 값 목록 또는 None(얼굴 없음)
                                # img가 None이면 입력이 끊긴 것 → 세션 종료
src.why                         # 얼굴 없음인 까닭과 할 일 (알 때만. 지금은 VBridger 입력만) → 세션이 스냅샷의 why로 넘겨요
src.close()
```

| 입력 | 값 | 얼굴 있음 판단 | 비고 |
|---|---|---|---|
| `vts` (기본) | VTS 기본 입력 약 18개 (`InputParameterListRequest`의 `defaultParameters`) | VTS `FaceFoundRequest` | `Mouse`·`Hand`·`FacePosition`으로 시작하는 값은 뺌. 미리보기는 값으로 그린 얼굴 그림(`glyph`). |
| `vbridger` | VBridger가 VTS로 보내는 값 전부: **VTS 기본 입력**의 얼굴 값 18개 + VBridger가 만든 **커스텀 입력** | **VBridger가 만든 값이 모두 기본값이거나, 값이 1초 넘게 그대로면 얼굴 없음** | VTS 자체 트래킹은 보통 꺼져 있고, 켜져 있으면 VBridger가 아니라 VTS 카메라의 얼굴이라서 VTS 판단은 안 써요. 아래 참고. |
| `webcam` | MediaPipe 블렌드셰이프 51개 | MediaPipe가 블렌드셰이프를 냈는지 | 카메라를 직접 열어서 VTS와 충돌할 수 있어요. **UI에서 숨김** (config의 source가 webcam일 때만 보임). |

**VBridger 입력 규칙**
- VBridger 값은 VTS 안에서 **두 곳으로 나뉘어** 들어와요. VTS는 기본 입력 이름(MouthSmile, EyeOpenLeft, FaceAngleX …)으로 커스텀 입력을 만들지 못하게 해서(오류 354), 이름이 같은 출력은 기본 입력에 바로 들어가고 나머지만 커스텀 입력이 돼요. 그래서 **커스텀 입력만 읽으면 웃음·눈·눈썹·고개가 통째로 빠져요** (0.9.8까지의 문제).
- 배우는 값은 `select_default_inputs` + `select_custom_inputs`로 골라요. 마법사·편집 탭·목록 보기도 같은 함수를 써요 (`vts_check.input_names`). 실제로 배우는 값과 화면 목록이 어긋나지 않게 하려는 거예요.
- 기본 입력 중 마이크(`Voice…`)·양손(`BothHands…`) 값은 빼요. VBridger가 아니라 VTS가 재는 값이고, 얼굴이 없어도 움직여서 '얼굴 있음' 판단이 틀려져요.
- VBridger가 있는지, 설정이 바뀌었는지는 **커스텀 입력만** 보고 판단해요. 기본 입력은 VBridger가 없어도 늘 있어요.
- **VBridger가 보내는 중인지(`is_sending`)는 VBridger가 만든 값으로만 봐요.** 1초 넘게 안 보내면 VTS가 그 값을 모두 `defaultValue`로 되돌리니까, 모두 기본값이면 바로 '얼굴 없음'이에요.
  - 그냥 두면 눈 값 0이 '감은 눈'이라 '눈 감기' 표정이 멈출 때마다 잘못 켜져요.
  - VTS 기본 값(웃음·눈 …)은 VTS 자체 트래킹도 움직이는데, 누가 보낸 값인지 VTS가 알려 주지 않아요. 그걸로 판단하면 VBridger를 끈 채 VTS 카메라의 얼굴로 녹화하게 돼요. 같은 까닭으로 `FaceFoundRequest`가 '찾음'이어도 얼굴 있음으로 치지 않아요 (안내 문구를 고를 때만 써요).
  - 실제 VBridger 녹화(1503줄)에서는 얼굴이 있는 동안 만든 값이 0.1초 넘게 멈춘 적이 없고, 모두 기본값인 줄도 없었어요. 만든 값이 몇 개 안 되는 설정도 괜찮아요: 입 값만 남기고 세어도 모두 기본값인 줄은 없었고, 얼굴이 있으면 1인 `VBridgerFaceFound`는 이름이 VBridger 프로그램 안에 들어 있어서 설정과 상관없이 오는 것으로 보여요.
  - 아직 구분 못 하는 것: VBridger가 멈춘 값을 계속 보내는 동안, VTS 자체 트래킹이 VBridger가 안 보내는 기본 값을 움직이면 '얼굴 있음'으로 봐요.
- VBridger가 만든 값의 **이름**은 VBridger를 꺼도 VTS에 남아요. 그래서 마법사는 이름이 있는지(`vbridger_found`)가 아니라 값이 오는지(`vbridger_sending`)를 보고 '연결됨'이라고 하고 VBridger를 골라 둬요.
- '얼굴 없음'인 까닭(`src.why`)은 '값이 안 와요'와 '값이 그대로예요' 두 가지예요. 같은 까닭은 얼굴이 돌아올 때까지 로그에 한 번만 적어요. 녹화 화면은 전체를, 실행·방송 녹화 화면은 첫 문장만 보여 줘요.
- 커스텀 입력 중 `addedBy`에 "vbridger"가 든 것을 우선 써요. 없으면 다른 플러그인 값을 쓰고 경고해요 (`input.vbridger_added_by`로 바꿀 수 있어요).
- 이 도구가 만든 파라미터(motions의 `param`)와 이 도구 이름으로 만든 값은 **빼요**. 자기 출력을 다시 입력으로 배우면 안 돼요.
- 커스텀 입력은 범위가 저마다 달라서 Min~Max를 0~1로 맞춰요 (`vbridger_normalize`). 기본 입력은 VTS 입력일 때와 같은 원래 숫자예요 (고개는 도 단위라 후보 찾기의 머리 필터가 그대로 동작해요).
- **VBridger 설정이 바뀌었는지**는 녹화·모델에 있는 커스텀 이름이 지금 **절반 이상 없는지**로 봐요 (`gone_names`). 일부만 없으면 0으로 두고 경고하고, 늘기만 했으면 그대로 이어 써요.
  - 실행·방송 녹화: `NamesChanged`로 멈추고 다시 녹화·학습하라고 알려요.
  - 표정 녹화: 막지 않아요. `open_to_record`가 `samples.csv`를 `samples_old….csv`로 옮겨 두고(지우지 않아요) 새로 시작해요. 설정을 되돌리면 지금 값과 맞는 파일을 다시 `samples.csv`로 써요. 모델 파일은 하나라서, 그사이 새로 학습했으면 학습은 다시 해야 해요 (`_model_status`가 녹화와 모델의 값 이름을 비교해요).
  - 다른 설정으로 녹화한 방송은 후보 찾기·반영에서 빼요 (`unlike_names`).
- **VBridger는 VTS에 연결할 때마다 커스텀 입력을 모두 지우고 다시 만들어요** (VBridger 실행 기록: 15개 지움 → 0.9초 쉼 → 0.1초 동안 15개 만듦). 그래서 값이 안 보여도 바로 '바뀜'으로 보지 않아요. 켤 때는 3초까지 다시 보고(`SETTLE_SEC`), 켜져 있을 때는 '얼굴 없음'으로 쉬다가 5초 넘게 없으면(`RECONNECT_SEC`) 바뀐 걸로 봐요. 그러면 표정 녹화는 입력을 끄고, 실행은 경고만 남기고 기다려서 설정을 되돌리면 이어져요.
- VBridger가 만든 값이 하나도 안 보이면 '바뀜'이 아니라 '찾지 못함'이에요. 이때는 녹화를 옮기지 않아요.
- 마지막으로 본 값·범위를 `INPUT_SNAPSHOT`에 남겨서 문제 보고 정보에 넣어요.
- **0.9.8까지의 데이터**(기본 얼굴 값이 없는 녹화, `has_face_values`로 구분): 새 녹화와 섞으면 그 값을 계속 못 배우니까 `use_source`가 `samples.csv`를 `samples_old.csv`로 옮겨 두고(지우지 않아요) 다시 녹화하라고 안내해요. 모델은 그대로 둬서, 새로 학습할 때까지 그때 배운 값으로 계속 실행돼요. 예전 방송 녹화는 없는 값이 0으로 채워져 엉뚱한 후보가 나오므로 후보 찾기·반영에서 빼요 (`unlike_names`).

**테스트용 끼우기:** `inputs.SOURCE_FACTORY`에 함수를 넣으면 `open_source`가 그걸 써요 (테스트의 `FakeSource`).

### 5.1 OBS 화면 (미리보기만 바꾸기)
VTS·VBridger 입력은 카메라를 열지 않아서 화면이 얼굴 그림이에요. 방송 카메라는 OBS가 쓰고 있으므로 **OBS에게 소스 스크린샷을 받아** 화면만 바꿔요.

```mermaid
flowchart LR
    SRC["입력 (VTS/VBridger)"] -- "값" --> OUT["(화면, 값)"]
    SRC -- "얼굴 그림" --> PICK{"OBS 화면<br/>3초 안에 받은 것 있음?"}
    OF["OBSFrames 스레드<br/>GetSourceScreenshot<br/>초당 2장 · 너비 320 · JPG"] --> PICK
    PICK -- "예" --> OUT
    PICK -- "아니오 (꺼짐·끊김)" --> OUT
```

- `open_source(cfg, names, preview=True)`가 `obs.enabled`이고 소스가 정해져 있으면 입력을 `OBSPreviewSource`로 감싸요. **값은 그대로**, 화면만 OBS 화면으로 바꿔요. 웹캠 입력은 이미 실제 화면이라 감싸지 않아요.
- 녹화·방송 녹화는 `preview=True`. **실행은 방송 녹화를 같이 할 때만**(또는 `use_in_run`) 받아요. 방송 중 부담을 줄이려는 거예요.
- `OBSFrames`: 백그라운드 스레드가 정해진 간격으로 받고 마지막 한 장만 들고 있어요. 한 장에 150ms를 넘기면 간격을 1.5배로(최대 5초), 다시 빨라지면 천천히 원래대로 돌려요. 실패하면 경고를 한 번만 남기고 `retry_sec`(5초)마다 다시 연결해요.
- 인증: Hello의 `challenge`·`salt`로 `base64(sha256(base64(sha256(비밀번호+salt)) + challenge))`. 틀리면 OBS가 종료 코드 4009로 끊어요 → "비밀번호가 맞지 않아요". 없는 소스는 요청 상태 코드 600 → "소스를 찾지 못했어요".
- 비밀번호는 `data/obs_password.txt`(git 제외). 저장소의 개발용 config.json에 들어가 커밋되는 일을 막아요. 문제 보고 정보에는 "있음/없음"만 넣어요.
- 쉬운 오류 문구: OBS 오류 문구에는 "OBS WebSocket"/"OBS 비밀번호"를 넣고, `FRIENDLY` 맨 앞에서 먼저 잡아요 (VTS 연결 거부 문구와 섞이지 않게).

---

## 6. 특징과 학습

### 6.1 특징
- 한 프레임 = 입력값 k개. 한 샘플 = **최근 15프레임(약 0.5초) 창의 평균 + 표준편차** → 2k개 (`window_features`, 실시간은 `OnlineWindow`).
- 평균은 "어떤 얼굴인지", 표준편차는 "움직이는 중인지(말하기 등)"를 담아요.

### 6.2 데이터
- `samples.csv`: `label, segment, 값1, 값2, …`. 녹화 버튼을 한 번 누를 때마다 segment 번호가 하나 늘어요.
- 첫 줄의 값 이름이 그 입력 방식의 기준 이름이에요. 이후 녹화·실행은 이 이름 순서로 값을 읽어요.

### 6.3 분류기
- 표정마다 **"이 표정인가 / 아닌가"를 따로** 판단하는 다중 출력 RandomForest (`n_estimators=150, max_depth=16, min_samples_leaf=3, class_weight=balanced`).
  - 한 번에 하나만 고르는 분류가 아니라서, "웃으면서 말하기"처럼 두 표정이 겹쳐도 각각 확률이 나와요.
- 학습 대상(`detected_labels`): action이 있는 레이블 + motions의 드라이버로 쓰이는 레이블. 나머지(neutral, talking 등)는 **반례로만** 써요.

### 6.4 말하면서 표정 짓기 합성
- 문제: 표정은 보통 입을 다물고 녹화하는데, 방송에서는 말하면서 웃어요.
- 해결: `allow_talking`인 표정의 프레임에서 **입 관련 값만 talking 녹화의 값으로 바꿔** 합성 샘플을 더해요 (`mix_with_talking`).
- 입 관련 값: `speech_indices`. VTS·웹캠은 이름 목록(`SPEECH_NAMES`), VBridger는 이름이 사람마다 달라서 키워드(`jaw`, `mouthopen`, `voice` …)로 찾아요.

### 6.5 검증
- 학습에 안 쓴 구간(segment가 3개 이상이면 마지막 segment, 아니면 각 segment의 뒤 20%)으로 평가해요.
- 보여 주는 값: 잡아냄 / 말하며 잡아냄 / talking 오발동 / 기타 오발동 (기준 확률 0.5).

### 6.6 모델 파일
`model.joblib` = `{version, detectors, features(값 이름), window, source}`.
버전이나 입력 방식이 다르면 불러오지 않고 "다시 학습하세요"라고 알려요 (녹화 데이터는 그대로 써요).

---

## 7. 실행 중 판단

```mermaid
flowchart LR
    IN["입력 1프레임"] --> WIN["OnlineWindow<br/>0.5초 창"] --> P["표정별 확률"]
    P --> TE["TriggerEngine<br/>그룹별 on/off"] --> AR["ActionRunner<br/>VTS 표정·핫키"]
    P --> ME["MotionEngine"]
    IN -- "in:입력값" --> ME --> INJ["VTS 파라미터 주입"]
    MG["ManualGuard<br/>사용자 조작 감지"] -- "그룹 양보" --> TE
    AR -- "도구가 보낸 명령" --> MG
    HK["전역 단축키 · GUI 버튼"] -- "명령 큐" --> LS["LiveSession"]
```

### 7.1 TriggerEngine — 오발동 방지
| 장치 | 기본값 | 의미 |
|---|---|---|
| 그룹 | `face` | 한 그룹에서는 **하나만** 켜져요. 여러 표정이 동시에 넘으면 확률이 가장 높은 것. |
| 지수 평활 | `smoothing_sec` 0.05 | 확률이 튀는 걸 줄여요 (시간 상수). |
| 히스테리시스 | 켜기 `on_threshold` 0.75 / 끄기 `off_threshold` 0.45 | 경계에서 깜빡이지 않게. |
| 계속 넘기 | `hold_sec` 0.2 | 켜기·끄기 모두 0.2초 동안 계속 기준을 넘어야 해요. |
| 쿨다운 | `cooldown_sec` 0 | 꺼진 뒤 이 시간 동안은 다시 켜지 않아요. |
| 최소 유지 | `min_active_sec` 0.8 | 켜진 뒤 0.8초 안에는 안 꺼져요. |

시간은 모두 초 단위라 입력 속도가 달라도 똑같이 동작해요. 켜기·끄기 기준과 쿨다운은 표정마다 따로 정할 수 있어요 (`labels[]`). 공통값을 바꾸면, 예전 공통값을 그대로 쓰던 표정만 같이 바뀌어요 (`apply_common_triggers`).

### 7.2 ActionRunner
- 레이블의 `action`(하나 또는 목록): `{"type":"expression","file":…,"fade":0.25}` 또는 `{"type":"hotkey","name"|"id":…,"toggle_off":true}`.
- 시작할 때 현재 모델의 표정·핫키 목록과 맞춰 보고, 없는 건 경고만 해요 (실행은 계속).

### 7.3 ManualGuard — 사용자가 직접 바꾸면 양보
- VTS `HotkeyTriggeredEvent`를 구독해서 사용자가 누른 핫키를 알아채요. **도구가 1.5초 안에 보낸 핫키는 제외**해요.
- 이벤트를 못 받는 경우를 대비해 `poll_sec`(0.5초)마다 표정 상태를 확인하고, 도구가 바꾸지 않은 변화를 수동 조작으로 봐요.
- 수동 조작이 있으면: 그 그룹에서 도구가 켠 다른 표정은 끄고, 사용자가 건드린 건 그대로 두고, `hold_sec` 동안 그 그룹은 자동 제어를 멈춰요. 사용자가 켠 표정이 켜져 있는 동안은 계속 양보해요.
- 전역 단축키와 VTS 핫키가 0.4초 안에 같이 눌리면 "키 조합이 겹친다"고 경고해요.

### 7.4 MotionEngine — 파라미터 연속 제어
- 종류: `wag`(흔들기: 진폭·속도가 드라이버 세기에 따라 커짐), `level`(값 하나: `range` 사이를 오감). `wag`에는 감정이 없을 때 가끔 살랑이는 `idle`을 붙일 수 있어요.
- 드라이버(`driven_by`): 레이블 이름(그 표정 확률) 또는 `in:입력값`(트래킹 값 그대로). 여러 개면 가장 큰 값.
- `input: [lo, hi]`로 드라이버를 0~1로 맞추고, `attack`/`release` 시간으로 부드럽게 따라가요.
- 같은 `param`을 여러 motion이 쓰면 값을 더해요. 시작할 때 VTS에 파라미터를 만들어요(이름은 영문·숫자 4~32자, VTS 규칙).
- **웹캠 전용 값 변환(`adapt_motions`)**: `bs:이름`(웹캠 블렌드셰이프)을 쓰는 motion을 VTS/VBridger 입력에서 쓰면, 비슷한 값으로 바꾸고 범위도 다시 계산해요 (`BS_TO_VTS`, VBridger는 `BS_TO_VBRIDGER`로 범위 보정). 원본 설정은 바꾸지 않아요.

### 7.5 실행 중 명령
GUI 버튼과 전역 단축키는 세션의 **명령 큐**에 넣고, 세션이 다음 프레임에 처리해요 (스레드 안전).

| 명령 | 동작 |
|---|---|
| `pause` | 일시정지/재개. 멈출 때 켜진 표정을 모두 꺼요. |
| `release_all` | 모두 끄기 + `hold_sec` 동안 모든 그룹 자동 켜짐 멈춤. |
| `toggle_triggers` | 표정 on/off만 끄고 파라미터만 계속. |
| `mark` | 방송 녹화에 ★ 표시 (후보 찾기에서 우선 확인). |

---

## 8. 방송 후보 찾기 (mining)

1. **기준 만들기**: 학습 데이터로 특징 정규화(StandardScaler)와 최근접 거리 모델을 만들어요. 학습/검증 구간의 거리 분포에서 `novelty_percentile`(99%)을 "새로운 얼굴" 기준으로 써요.
2. **표정 에피소드**: 녹화 프레임마다 표정 확률을 구하고, `episode_on`(0.3)을 넘는 구간을 `episode_keep`·`min_sec`·`max_gap_sec`으로 이어 붙여요.
   시간 창은 실제보다 **약 w/2(7프레임) 늦게** 켜지고 꺼지므로, 구간을 그만큼 앞으로 당겨요.
3. **새 패턴**: 아는 표정 근처가 아니고 기준 거리보다 먼 구간을 모아 **HDBSCAN**으로 묶어요 (`min_cluster_size` 3, 최대 `max_clusters` 12).
4. **★ 표시**: 위에서 안 잡힌 표시 지점 주변(−0.5초~+1.5초)도 후보로 넣어요.
5. **검토 페이지**: `review_template.html`에 데이터를 넣어 `mine/review_*.html`을 만들어요. 사용자가 썸네일을 보고 ✓/✗·레이블을 골라 `review.json`으로 저장해요.
6. **반영**: `apply_review`가 고른 구간을 `samples.csv`에 새 segment로 더하고, 반영한 ID를 `applied.json`에 남겨 **다시 후보로 나오지 않게** 해요. 새 레이블이면 설정에 추가해요(action은 사용자가 지정).

---

## 9. 설정 (`config.json`)

없으면 기본값으로 만들고, 읽을 때 빠진 칸을 기본값으로 채워요(`fill_defaults`). 레이블의 key·name이 겹치면 `AppError`.

| 칸 | 내용 |
|---|---|
| `input` | `source`(vts/vbridger/webcam), `vts_fps`, 뺄 접두어, VBridger 옵션 |
| `vts` | `host`, `port`, `plugin_name`, `plugin_developer` (3~32자, 벗어나면 기본값 "Auto Expression"/"Vface-auto") |
| `labels[]` | `key`, `name`, `group`(기본 face), `allow_talking`, `action`, `trigger`, 표정별 `on_threshold`·`off_threshold`·`cooldown_sec` |
| `talking_label` | 말하기 레이블 이름 (기본 `talking`) |
| `detection` | 7.1의 값들 + `window_sec` 0.5 |
| `train` | `mix_talking` |
| `manual` | `enabled`, `hold_sec`, `poll_sec` |
| `hotkeys` | `enabled`, `pause`, `mark`, `release_all`, `toggle_triggers` (pynput 형식) |
| `motions[]` | `param`, `type`, `driven_by`, `input`, `amplitude`/`speed_hz`/`center`/`range`, `attack`/`release`, `idle` |
| `stream` | 썸네일 fps·너비 |
| `obs` | `enabled`, `host`, `port`(4455), `source`, `fps`(2), `width`(320), `use_in_run`(false), `retry_sec`(숨김, 5). 비밀번호는 여기 말고 `data/obs_password.txt` |
| `mine` | 8장의 값들 |
| `triggers_enabled`, `setup_done`, `camera` | 기타 |

---

## 10. 파일 배치

```
(앱 폴더 = exe 옆, 개발 중엔 저장소 루트)
├─ config.json
└─ data/
   ├─ vts_token.txt            VTS 인증 토큰 (다음부터 허용 팝업 없음)
   ├─ obs_password.txt         OBS WebSocket 비밀번호 (OBS 화면을 켰을 때만)
   ├─ face_landmarker.task     웹캠 입력용 MediaPipe 모델 (처음 쓸 때 내려받음)
   ├─ logs/app_YYYYMMDD.log    파일 로그 (최근 10개 유지)
   └─ vts/ | vbridger/ | webcam/     ← 입력 방식마다 따로 (값 종류가 달라 섞을 수 없어요)
      ├─ samples.csv            (vbridger/samples_old….csv: 0.9.8까지의 녹화나 다른 VBridger 설정의 녹화를 따로 둔 것)
      ├─ model.joblib
      ├─ streams/YYYYMMDD_HHMMSS/ frames.csv (frame,t,face,mark,값…) · thumbs/*.jpg · meta.json
      └─ mine/ review_*.html · applied.json
```
`data/`는 얼굴 데이터·토큰이 있어서 git에 올리지 않아요. v4 이전처럼 `data/` 바로 아래에 있던 파일은 웹캠 데이터로 보고 `data/webcam/`으로 옮겨요(`migrate_layout`).

---

## 11. GUI 구조와 스레드

### 11.1 화면
- 메인 창 탭: **① 표정·움직임 · ② 녹화·학습 · ③ ▶ 실행 · 방송 녹화·후보 · 설정**. 위쪽에 VTS 연결 상태 칩과 "다음 할 일", 아래에 접히는 로그 줄. 색·문구·구성 요소 규칙은 저장소 루트의 [DESIGN.md](../DESIGN.md)를 봐요.
- 처음 실행(`setup_done`이 false이고 모델이 없음)이면 **마법사**가 자동으로 열려요: 환영 → 연결 → 입력 방식 → 표정 고르기 → 녹화 → 학습 → 완료(테스트/실행 시작).
- 도움말 메뉴: 문제 보고용 정보 복사, 로그 폴더 열기, README, 버전 정보.

### 11.2 스레드
| 스레드 | 하는 일 |
|---|---|
| 메인(Qt) | 화면만. 무거운 일은 하지 않아요. |
| `SessionWorker` | 녹화·방송 녹화·실행 세션의 `step()`을 반복하고 결과를 신호로 보내요. |
| `TaskWorker` | 학습·VTS 확인·후보 찾기 같은 한 번짜리 작업. `AppError`는 그대로, 다른 오류는 트레이스백과 함께 `failed`로. |
| `StatusWatcher` | 3초마다 VTS API가 켜져 있는지 가볍게 확인 (인증 없이). |
| `OBSFrames` (파이썬 스레드) | OBS 화면 켰을 때 녹화·방송 녹화 동안만. 세션을 닫을 때 같이 멈춰요. |
| pynput 리스너 | 전역 단축키 → 세션 명령 큐. |

- 모든 작업 스레드는 `gui_common`의 **등록부**에 기록돼요(`_track`). 종료할 때 `stop_all_threads(8000)`로 멈춤 신호를 보내고 기다려요.
- 그래도 안 끝난 작업이 있으면, Qt 정리 단계에서 "QThread: Destroyed while thread is still running"으로 죽지 않도록 **로그를 남긴 뒤 정리 단계를 건너뛰고** 끝내요. 윈도우는 `TerminateProcess`, 그 밖은 `os._exit`.

### 11.3 로그
- 코어는 `log()`만 불러요. GUI는 `set_log_handler`로 로그를 신호(`LogBus`)에 연결해서 로그 창에 보여요.
- 파일 로그는 `enable_file_log()`: 날짜별 파일, `faulthandler`(프로그램이 통째로 죽어도 마지막 위치 기록), 예상치 못한 오류(메인·스레드) 기록. Qt 경고도 로그로 보내요.
- **안전장치** (0.9.7에서 추가):
  - 로그 창이 만들어지기 전에 온 로그는 모아 뒀다가 창이 생기면 보여 줘요.
  - 오류를 기록하다가 또 오류가 나면 다시 `log()`를 부르지 않고 파일에만 남겨요 (예전에는 무한 반복 → 스택 오버플로로 죽었어요).
  - 창을 정리한 뒤에는 로그를 파일·콘솔로만 보내요 (사라지는 로그 창에 쓰다가 죽지 않게).

---

## 12. 오류 처리 원칙
- 사용자가 고칠 수 있는 문제는 `AppError`에 **무엇을 하면 되는지**를 담아 던져요. CLI는 출력 후 종료, GUI는 알림창.
- GUI는 `gui_common.FRIENDLY`로 흔한 기술 오류(연결 거부, DLL 등)를 쉬운 문구로 바꿔요.
- 실행 중 일부 실패(표정 파일 없음, 파라미터 생성 실패, 주입 실패)는 **경고만 하고 계속** 돌아요. 주입 실패 경고는 1번째·100번째에만 보여요.
- VTS 인증 이름이 거부되면(3~32자 규칙) 기본값으로 보정하고 알려요.

---

## 13. 패키징과 배포
- PyInstaller onedir (`packaging/vts_auto.spec`): `VTSAutoExpression.exe`(GUI)와 `vts_auto_cli.exe`(CLI)를 한 폴더에.
- 윈도우 exe는 시작할 때 `winlibs.preload()`로 scikit-learn DLL을 먼저 올려요. Qt·OpenCV·MediaPipe를 먼저 올린 뒤 scikit-learn을 부르면 PC에 따라 `vcomp140.dll` 오류가 나기 때문이에요.
- GitHub Actions (`.github/workflows/build-windows.yml`, 태그 `v*` 또는 수동 실행, Python 3.11): 설치 → 빌드 → README·테스터 안내 넣기 → `selftest` → GUI 스모크(창을 띄워 스크린샷 저장 후 종료) → 로그·스크린샷·exe 아티팩트.
- 배포 방식: 테스터에게 `0.9.x-beta` 폴더를 나눠 주고 **도움말 → 문제 보고용 정보 복사**로 피드백을 받아요.

---

## 14. 테스트
- 실제 VTS·웹캠 없이 돌려요: 가짜 입력(`FakeSource`)과 **실제 VTS 규칙을 흉내 내는** 가짜 서버(`tests/mock_vts.py`, 인증 이름 3~32자 등).
- 순서와 목록은 `tests/README.md`. 마법사 테스트가 만든 데이터를 뒤 테스트(`wizard_main`, `editor`, `status`)가 써요.
- 윈도우 전용 문제: `test_encoding`(cp1252 콘솔), `test_shutdown`(종료 시 QThread), `test_early_log`(이른 로그·로그 창 오류).
- 테스트에서 한글이 든 파일은 **항상 `encoding="utf-8"`**로 읽고 써요 (한국어 윈도우 기본 cp949에서 깨져요).
- 로컬은 테스트용 가상환경 `.venv-test`(git 제외)를 써요. 만드는 법은 `tests/README.md`.

---

## 15. 설계 결정 기록

| 결정 | 이유 | 대안과 버린 이유 |
|---|---|---|
| 기본 입력을 VTS 트래킹으로 | 카메라를 두 프로그램이 같이 열 수 없고, 아이폰·안드로이드 트래킹도 그대로 받을 수 있어요. | 웹캠 직접: 값은 더 많지만 VTS와 충돌 → 숨김 옵션으로만 남김. |
| 입력별 데이터 폴더 분리 | 값의 종류·범위가 달라 한 모델로 섞을 수 없어요. | 한 폴더 + 변환: 변환 오차가 학습에 섞임. |
| 표정별 독립 분류(다중 출력) | 표정이 겹칠 수 있고, 표정마다 기준을 따로 둘 수 있어요. | 하나만 고르는 분류: "말하며 웃기"를 표현 못함. |
| 0.5초 창 평균+표준편차 | 가볍고(실시간 30fps), 순간 튀는 값에 덜 민감해요. | 시퀀스 모델: 데이터가 적은 개인 녹화에 과함. |
| 말하며 표정 합성 | 녹화를 2배로 시키지 않고도 말할 때 잡아내요. | 직접 녹화: 사용자 부담 큼. |
| 히스테리시스 + 연속 프레임 + 최소 유지 | 방송 화면에서 표정이 깜빡이는 게 가장 거슬려요. | 단순 기준값: 깜빡임. |
| 수동 조작 시 양보 | 방송인이 직접 누른 표정을 도구가 덮으면 안 돼요. | 무시: 사용자와 싸움. |
| 미리보기는 OBS 스크린샷으로 | 방송 카메라는 OBS가 쥐고 있어서 직접 열 수 없어요. 스크린샷은 작고 드물게 받으면 OBS 부담이 작아요. | VBridger로 역전송: VBridger는 그림을 그리지 않음. VTS API 캡처: 해당 요청을 찾지 못함. OBS 가상 카메라: 영상을 계속 받아 더 무거움. ARKit 3D 뷰어: 무거운 의존성. |
| 맞지 않는 VBridger 녹화는 이름만 바꿔 따로 두기 | 설정이 다르면 값 종류가 달라 이어 쓸 수 없지만, 설정은 되돌릴 수 있으니 녹화를 잃으면 안 돼요. | 지우기: 되돌릴 수 없음. 없는 값을 0으로 채워 이어 쓰기: 학습 데이터가 망가짐. 설정마다 폴더 나누기: 지금 어떤 설정인지 VTS에서 알 수 없음. |
| `vts_core` 입구 유지 | 나누기 전 코드·테스트를 그대로 돌리면서 코어를 기능별로 나눌 수 있어요. | 모든 import 수정: 변경 범위가 커서 테스트 신뢰가 떨어짐. |

---

## 16. 아직 확인 못 한 것 · 한계
- 실제 VBridger로 확인한 것 (2026-12): 플러그인 이름은 "VBridger", 기본 설정은 커스텀 입력을 15개만 만들고(몸 기울기·위치, JawOpen, MouthPucker …), 웃음·눈·눈썹·고개는 VTS 기본 입력으로 들어와요. VTS에 연결할 때마다 커스텀 입력을 지웠다가 1초쯤 뒤 다시 만들어요.
- **실제 VBridger로 아직 확인 필요**: 웹캠 전용 값 → VTS/VBridger 변환 범위(특히 눈 크게 뜨기 → EyeOpen), 얼굴을 놓쳤을 때 값이 어떻게 되는지(멈추는지, 커스텀 값 `VBridgerFaceFound`가 0이 되는지 — 그렇다면 '얼굴 있음' 판단에 쓸 수 있어요).
  → 사용자가 VBridger 환경에서 **문제 보고용 정보**를 주면 `INPUT_SNAPSHOT`으로 확인해요.
- VBridger 설정을 실제로 바꿔 가며 녹화해 본 적은 아직 없어요 (가짜 VTS로만 확인: `tests/test_vbridger_change.py`).
- 커스텀 입력을 하나도 만들지 않는 VBridger 설정에서는 이 입력을 쓸 수 없어요. VBridger가 있는지를 커스텀 입력으로만 알 수 있어요.
- CI는 Python 3.11에서 빌드·`selftest`·GUI 스모크만 하고 `tests/`는 돌리지 않아요. 로컬(3.13, PySide6 6.12)에서만 보이는 종료 문제가 있었어요.
- 모델은 개인·입력 방식 전용이라, 트래킹 장비나 VBridger 설정 파일을 바꾸면 다시 녹화·학습해야 해요.
- 개발용 `config.json`이 저장소에 있어요. 테스트가 이 파일을 읽어서, 빼려면 테스트용 config로 먼저 옮겨야 해요.
