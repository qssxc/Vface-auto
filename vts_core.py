"""
VTS Auto Expression — 코어 (CLI와 GUI가 함께 쓰는 부분)

입력(웹캠 MediaPipe 또는 VTube Studio 트래킹) → 0.5초 시간 창 → 표정별 독립 분류기
  ├→ 그룹별 오발동 방지 → 표정/핫키 on/off   (수동 조작 감지 시 그 그룹은 양보)
  └→ 모션 엔진 → 파라미터 연속 제어
방송 녹화 → 에피소드 → 후보·새 패턴 → 검토 페이지 → 학습 데이터 추가
"""
import csv
import json
import math
import queue
import random
import re
import select
import shutil
import sys
import threading
import time
import urllib.request
import uuid
from collections import deque
from pathlib import Path

APP_VERSION = "0.9.5-beta"
MODEL_VERSION = 3

# ----------------------------------------------------------------------------
# 경로: exe로 묶였을 때는 exe 옆 폴더에 설정·데이터를 둬요
# ----------------------------------------------------------------------------
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
CONFIG_PATH = APP_DIR / "config.json"
DATA_ROOT = APP_DIR / "data"
TOKEN_PATH = DATA_ROOT / "vts_token.txt"
FACE_MODEL_PATH = DATA_ROOT / "face_landmarker.task"
TEMPLATE_PATH = RES_DIR / "review_template.html"
FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                  "face_landmarker/float16/1/face_landmarker.task")

# 입력 소스별 데이터 폴더 (use_source가 설정)
SOURCE = None
SRC_DIR = DATA_PATH = MODEL_PATH = STREAMS_DIR = MINE_DIR = APPLIED_PATH = None


def use_source(source):
    """입력 소스마다 학습 데이터·모델·방송 녹화를 따로 둬요 (값의 종류가 달라서 섞을 수 없어요)."""
    global SOURCE, SRC_DIR, DATA_PATH, MODEL_PATH, STREAMS_DIR, MINE_DIR, APPLIED_PATH
    if source not in SOURCES:
        raise AppError(f"input.source는 {list(SOURCES)} 중 하나여야 해요: {source!r}")
    SOURCE = source
    SRC_DIR = DATA_ROOT / source
    DATA_PATH = SRC_DIR / "samples.csv"
    MODEL_PATH = SRC_DIR / "model.joblib"
    STREAMS_DIR = SRC_DIR / "streams"
    MINE_DIR = SRC_DIR / "mine"
    APPLIED_PATH = MINE_DIR / "applied.json"


def migrate_layout():
    """v4 이전(data/ 바로 아래) 데이터는 웹캠 데이터라서 data/webcam/ 으로 옮겨요."""
    old = [DATA_ROOT / n for n in ("samples.csv", "model.joblib", "streams", "mine")]
    if not any(p.exists() for p in old):
        return
    dst = DATA_ROOT / "webcam"
    dst.mkdir(parents=True, exist_ok=True)
    for p in old:
        if p.exists() and not (dst / p.name).exists():
            shutil.move(str(p), str(dst / p.name))
    log("[안내] 기존 데이터를 data/webcam/ 으로 옮겼어요 (입력 소스별 폴더 구조).")


# ----------------------------------------------------------------------------
# 로그·오류: CLI는 print, GUI는 로그 창으로
# ----------------------------------------------------------------------------
class AppError(Exception):
    """사용자에게 보여줄 오류 (CLI는 출력 후 종료, GUI는 알림창)."""


_log_fn = print
_recent = deque(maxlen=400)       # 문제 보고용 최근 로그
_log_file = None
_log_lock = threading.Lock()


def set_log_handler(fn):
    global _log_fn
    _log_fn = fn or print


def log(*parts):
    msg = " ".join(str(p) for p in parts)
    stamp = time.strftime("%H:%M:%S")
    _recent.append(f"{stamp}  {msg}")
    if _log_file:
        with _log_lock:
            try:
                _log_file.write(f"{time.strftime('%Y-%m-%d')} {stamp}  {msg}\n")
                _log_file.flush()
            except Exception:
                pass
    try:
        _log_fn(msg)
    except UnicodeEncodeError:  # 한글을 못 쓰는 콘솔(영어 윈도우·파이프)에서도 멈추지 않게
        try:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            print(msg.encode(enc, "replace").decode(enc, "replace"))
        except Exception:
            pass
    except Exception:
        pass


def fix_console_encoding():
    """콘솔/파이프 출력을 UTF-8로 맞추고, 그래도 못 쓰는 글자는 ?로 바꿔요 (영어 윈도우 등에서 멈춤 방지)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def recent_log(n=200):
    return list(_recent)[-n:]


def log_dir():
    return DATA_ROOT / "logs"


def enable_file_log(keep=10):
    """로그를 data/logs/app_날짜.log 에도 남기고, 예상치 못한 오류(트레이스백)도 기록해요."""
    global _log_file
    import traceback
    d = log_dir()
    d.mkdir(parents=True, exist_ok=True)
    for old in sorted(d.glob("app_*.log"))[:-keep]:
        try:
            old.unlink()
        except Exception:
            pass
    if _log_file:
        return d
    _log_file = open(d / f"app_{time.strftime('%Y%m%d')}.log", "a", encoding="utf-8")
    _log_file.write(f"\n===== 시작 {time.strftime('%Y-%m-%d %H:%M:%S')}  v{APP_VERSION} =====\n")
    _log_file.flush()
    try:  # 프로그램이 통째로 죽는 경우(강제 종료)에도 마지막 호출 위치를 로그에 남겨요
        import faulthandler
        faulthandler.enable(file=_log_file, all_threads=True)
    except Exception:
        pass
    prev = sys.excepthook

    def hook(t, v, tb):
        try:
            log("[예상치 못한 오류]\n" + "".join(traceback.format_exception(t, v, tb)))
        except Exception:
            pass
        try:
            prev(t, v, tb)
        except Exception:
            pass
    sys.excepthook = hook

    def thook(args):
        try:
            log(f"[예상치 못한 오류 · 스레드 {args.thread.name if args.thread else '?'}]\n"
                + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass
    threading.excepthook = thook
    return d


INPUT_SNAPSHOT = {}   # VBridger 입력이 마지막으로 본 값 (문제 보고용)


def diagnostics(cfg, vts_state=None):
    """테스터가 문제를 보고할 때 붙여 넣을 정보. 얼굴 데이터·영상은 넣지 않아요."""
    import platform
    lines = [f"VTS Auto Expression v{APP_VERSION}" + (" (exe)" if FROZEN else " (python)"),
             f"OS: {platform.platform()}  |  Python {platform.python_version()}",
             f"입력: {cfg['input']['source']}  |  VTS 주소: {cfg['vts']['host']}:{cfg['vts']['port']}"]
    if vts_state:
        lines.append("VTS 상태: " + ("연결됨 " + str(vts_state.get("version", "")) if vts_state.get("ok") else "연결 안 됨"))
    try:
        b = load_model()
        lines.append(f"모델: 표정 {len(b['detectors'].labels)}개 {b['detectors'].labels}, 입력값 {len(b['features'])}개")
    except Exception as e:
        lines.append(f"모델: 없음/사용 불가 ({str(e).splitlines()[0]})")
    lines.append(f"녹화: {sample_counts()}")
    lines.append(f"방송 녹화: {len(list_sessions())}개")
    labels = [(l['name'], l.get('group'), (l.get('action') or {}).get('type') if isinstance(l.get('action'), dict) else
               ('여러 개' if l.get('action') else None)) for l in cfg['labels']]
    lines.append(f"표정 설정: {labels}")
    lines.append(f"움직임: {[(m.get('param'), m.get('type'), m.get('driven_by')) for m in cfg.get('motions', [])]}")
    d = cfg["detection"]
    lines.append(f"감지: 켜짐 {d['on_threshold']} / 꺼짐 {d['off_threshold']} / 연속 {d['hold_frames']} / 유지 {d['min_active_sec']}  |  "
                 f"표정 on/off {'사용' if cfg.get('triggers_enabled', True) else '안 함'}  |  "
                 f"수동 양보 {'켬' if cfg['manual']['enabled'] else '끔'} {cfg['manual']['hold_sec']}초  |  "
                 f"단축키 {'켬' if cfg['hotkeys'].get('enabled', True) else '끔'}")
    if INPUT_SNAPSHOT:
        sn = INPUT_SNAPSHOT
        lines.append(f"입력 확인 ({sn['source']}, {sn['time']}): VTS 얼굴 인식={sn.get('vts_found')}  값 움직임={sn.get('moving')}")
        lines.append(f"  커스텀 입력 {len(sn['custom'])}개: " + ", ".join(f"{n}({by})" for n, by in sn["custom"][:20]))
        lines.append("  받은 값 (원래 값 → 0~1): " + ", ".join(
            f"{n}={raw:.3g}[{lo:g}~{hi:g}]→{v:.2f}" for n, raw, lo, hi, v in sn["values"][:12]))
    lines.append("")
    lines.append("----- 최근 로그 -----")
    lines += recent_log(200)
    return "\n".join(lines)


def vts_api_state(vcfg, timeout=1.5):
    """인증 없이 VTS API가 켜져 있는지만 확인 (상태 표시용)."""
    import websocket
    ws = websocket.create_connection(f"ws://{vcfg['host']}:{vcfg['port']}", timeout=timeout)
    try:
        rid = uuid.uuid4().hex[:8]
        ws.send(json.dumps({"apiName": "VTubeStudioPublicAPI", "apiVersion": "1.0", "requestID": rid,
                            "messageType": "APIStateRequest"}))
        while True:
            r = json.loads(ws.recv())
            if r.get("requestID") == rid:
                d = r.get("data", {})
                return {"ok": bool(d.get("active", True)), "version": d.get("vTubeStudioVersion", "")}
    finally:
        ws.close()


# ----------------------------------------------------------------------------
# 특징(입력값) 이름
# ----------------------------------------------------------------------------
# 웹캠(MediaPipe): ARKit 호환 블렌드셰이프 51개
BLENDSHAPE_NAMES = [
    "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight",
    "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight",
    "eyeLookOutLeft", "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight",
    "eyeSquintLeft", "eyeSquintRight", "eyeWideLeft", "eyeWideRight",
    "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose",
    "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight",
    "mouthFunnel", "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight",
    "mouthPressLeft", "mouthPressRight", "mouthPucker", "mouthRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight",
]
# 말할 때 주로 움직이는 값 ('말하면서 표정' 합성 데이터에서 talking 샘플로부터 가져옴)
SPEECH_NAMES = {
    # 웹캠
    "jawOpen", "jawForward", "jawLeft", "jawRight", "mouthClose", "mouthFunnel", "mouthPucker",
    "mouthLowerDownLeft", "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthPressLeft", "mouthPressRight",
    # VTS
    "MouthOpen", "MouthX", "VoiceVolume", "VoiceFrequency", "VoiceVolumePlusMouthOpen",
}

DEFAULT_CONFIG = {
    "camera": 0,
    "input": {"source": "vts", "vts_fps": 30,
              "vts_exclude_prefixes": ["Mouse", "Hand", "FacePosition"],
              # VBridger: VTS에 '커스텀 입력'으로 들어온 VBridger 출력을 읽어요
              "vbridger_added_by": "auto",      # auto = 'VBridger'가 만든 값 우선, 없으면 다른 플러그인 값 전부
              "vbridger_normalize": True,       # 출력마다 다른 범위(Min~Max)를 0~1로 맞춰요
              "vbridger_still_sec": 1.0},       # 값이 이 시간 넘게 그대로면 '얼굴 없음'으로 봐요
    "talking_label": "talking",
    "vts": {"host": "localhost", "port": 8001,
            "plugin_name": "Auto Expression", "plugin_developer": "Vface-auto"},
    "labels": [
        {"key": "0", "name": "neutral"},
        {"key": "1", "name": "talking"},
        {"key": "2", "name": "xd_face", "group": "face",
         "action": {"type": "expression", "file": "XD.exp3.json"}},
        {"key": "3", "name": "happy", "group": "face", "allow_talking": True,
         "action": {"type": "expression", "file": "Smile.exp3.json"}},
    ],
    "detection": {"on_threshold": 0.75, "off_threshold": 0.45, "hold_frames": 6,
                  "min_active_sec": 0.8, "smoothing": 0.5, "window_frames": 15},
    "train": {"mix_talking": True},
    "triggers_enabled": True,
    "manual": {"enabled": True, "hold_sec": 10, "poll_sec": 0.5},
    "hotkeys": {"enabled": True,
                "pause": "<ctrl>+<alt>+<shift>+p",
                "mark": "<ctrl>+<alt>+<shift>+m",
                "release_all": "<ctrl>+<alt>+<shift>+x",
                "toggle_triggers": "<ctrl>+<alt>+<shift>+t"},
    "motions": [],
    "setup_done": False,
    "stream": {"thumb_fps": 5, "thumb_width": 160},
    "mine": {"episode_on": 0.3, "episode_keep": 0.15, "min_frames": 8, "max_gap": 10,
             "max_per_label": 40, "novel_min_frames": 15, "novelty_percentile": 99, "novelty_scale": 1.0,
             "min_cluster_size": 3, "max_clusters": 12},
}
SECTIONS = ("input", "vts", "detection", "train", "manual", "hotkeys", "stream", "mine")


# ----------------------------------------------------------------------------
# 설정
# ----------------------------------------------------------------------------
def plugin_ids(vcfg):
    """VTS는 플러그인 이름·개발자 이름을 3~32자로 받아요. 벗어나면 기본값을 써요 (0.9.3 이전 기본값 "me"는 2자라 거부됨)."""
    out = []
    for key in ("plugin_name", "plugin_developer"):
        v = str(vcfg.get(key) or "").strip()
        out.append(v if 3 <= len(v) <= 32 else DEFAULT_CONFIG["vts"][key])
    return tuple(out)


def fill_defaults(cfg):
    for k, v in DEFAULT_CONFIG.items():
        if k not in cfg:
            cfg[k] = json.loads(json.dumps(v))
    for sect in SECTIONS:
        cfg.setdefault(sect, {})
        for k, v in DEFAULT_CONFIG[sect].items():
            cfg[sect].setdefault(k, v)
    keys = [str(l["key"]) for l in cfg["labels"]]
    if len(keys) != len(set(keys)):
        raise AppError("config.json의 labels에 같은 key가 중복돼 있어요.")
    names = [l["name"] for l in cfg["labels"]]
    if len(names) != len(set(names)):
        raise AppError("config.json의 labels에 같은 name이 중복돼 있어요.")
    for l in cfg["labels"]:
        l.setdefault("group", "face")
    cfg["vts"]["plugin_name"], cfg["vts"]["plugin_developer"] = plugin_ids(cfg["vts"])
    return cfg


def load_config():
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False), encoding="utf-8")
        log(f"[안내] 기본 config.json을 만들었어요: {CONFIG_PATH}")
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise AppError(f"config.json 형식 오류 ({e.lineno}번째 줄): {e.msg}")
    fill_defaults(cfg)
    migrate_layout()
    use_source(cfg["input"]["source"])
    return cfg


def save_config(cfg):
    clean = json.loads(json.dumps(cfg))
    CONFIG_PATH.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")


# ----------------------------------------------------------------------------
# 시간 창 특징: 최근 N프레임의 평균 + 표준편차
# ----------------------------------------------------------------------------
def window_features(frames, w):
    """frames: (n, k) → (n, 2k). 각 프레임은 '자기 포함 직전 w프레임'으로 계산."""
    import numpy as np
    F = np.asarray(frames, dtype=float)
    n = len(F)
    if n == 0:
        return np.zeros((0, F.shape[1] * 2 if F.ndim == 2 else 0))
    c1 = np.vstack([np.zeros((1, F.shape[1])), np.cumsum(F, 0)])
    c2 = np.vstack([np.zeros((1, F.shape[1])), np.cumsum(F * F, 0)])
    end = np.arange(1, n + 1)
    start = np.maximum(0, end - w)
    cnt = (end - start)[:, None]
    mean = (c1[end] - c1[start]) / cnt
    var = np.maximum((c2[end] - c2[start]) / cnt - mean ** 2, 0)
    return np.hstack([mean, np.sqrt(var)])


class OnlineWindow:
    def __init__(self, w):
        self.buf = deque(maxlen=w)

    def push(self, feat):
        import numpy as np
        self.buf.append(feat)
        F = np.array(self.buf, dtype=float)
        return np.concatenate([F.mean(0), F.std(0)])

    def clear(self):
        self.buf.clear()


# ----------------------------------------------------------------------------
# 입력 소스
# ----------------------------------------------------------------------------
def ensure_face_model():
    if FACE_MODEL_PATH.exists():
        return
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    log("[안내] MediaPipe 얼굴 모델 다운로드 중 (최초 1회, 약 4MB)...")
    try:
        urllib.request.urlretrieve(FACE_MODEL_URL, FACE_MODEL_PATH)
    except Exception as e:
        raise AppError(f"MediaPipe 얼굴 모델을 받지 못했어요: {e}\n"
                       f"인터넷 연결을 확인하거나, 아래 파일을 직접 받아 {FACE_MODEL_PATH} 에 두세요:\n{FACE_MODEL_URL}")


class WebcamSource:
    """웹캠 + MediaPipe → 블렌드셰이프 51개. VTS가 웹캠 트래킹을 쓰는 중이면 카메라가 겹칠 수 있어요."""
    kind = "webcam"

    def __init__(self, cfg, names=None):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        ensure_face_model()
        self.cv2, self.mp = cv2, mp
        opts = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(FACE_MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO, output_face_blendshapes=True, num_faces=1)
        self.landmarker = vision.FaceLandmarker.create_from_options(opts)
        cam = cfg.get("camera", 0)
        self.cap = cv2.VideoCapture(cam)
        if not self.cap.isOpened():
            self.landmarker.close()
            raise AppError(f"카메라 {cam}번을 열 수 없어요. 다른 프로그램(VTS 웹캠 트래킹 등)이 쓰고 있는지, "
                           "설정의 카메라 번호가 맞는지 확인하세요.")
        self.names = list(BLENDSHAPE_NAMES)
        self.t0 = time.monotonic()
        self.last_ts = -1

    def read(self):
        """(표시용 이미지, 값 리스트 or None). 카메라가 끊기면 (None, None)."""
        ok, frame = self.cap.read()
        if not ok:
            return None, None
        rgb = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        ts = max(int((time.monotonic() - self.t0) * 1000), self.last_ts + 1)
        self.last_ts = ts
        res = self.landmarker.detect_for_video(img, ts)
        display = self.cv2.flip(frame, 1)
        if not res.face_blendshapes:
            return display, None
        scores = {c.category_name: c.score for c in res.face_blendshapes[0]}
        return display, [scores.get(n, 0.0) for n in self.names]

    def close(self):
        try:
            self.cap.release()
            self.landmarker.close()
        except Exception:
            pass


class VTSSource:
    """VTube Studio가 이미 하고 있는 트래킹 값을 API로 받아와요 (웹캠·아이폰·안드로이드 무엇이든).
    카메라를 따로 열지 않아서 VTS와 충돌하지 않아요. 화면에는 값으로 그린 얼굴 그림이 나와요."""
    kind = "vts"

    def __init__(self, cfg, names=None):
        self.client = VTSClient(cfg["vts"], role="입력")
        self.client.authenticate()
        self.interval = 1.0 / max(1.0, min(float(cfg["input"].get("vts_fps", 30)), 50.0))
        self.last = 0.0
        avail = self._fetch()
        if not avail:
            raise AppError("VTS에서 트래킹 값을 받지 못했어요. VTS에 모델이 불러와져 있고 트래킹이 켜져 있는지 확인하세요.")
        excl = tuple(cfg["input"].get("vts_exclude_prefixes", []))
        discovered = [n for n in avail if not n.startswith(excl)]
        self.names = list(names) if names else discovered
        missing = [n for n in self.names if n not in avail]
        if missing:
            log(f"[경고] VTS에 없는 입력값은 0으로 처리해요: {missing[:8]}{' …' if len(missing) > 8 else ''} "
                "(학습할 때와 트래킹 방식이 바뀌었나요?)")
        self.values = avail

    def _fetch(self):
        d = self.client.request("InputParameterListRequest")
        return {p["name"]: float(p.get("value", 0.0)) for p in d.get("defaultParameters", [])}

    def read(self):
        wait = self.interval - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        try:
            self.values = self._fetch()
            found = bool(self.client.request("FaceFoundRequest").get("found", True))
        except Exception as e:
            log(f"[오류] VTS 입력 연결이 끊겼어요: {e}")
            return None, None
        img = draw_face_glyph(self.values, found)
        if not found:
            return img, None
        return img, [self.values.get(n, 0.0) for n in self.names]

    def close(self):
        self.client.close()


def own_param_names(cfg):
    return {m.get("param") for m in cfg.get("motions", []) if m.get("param")}


def select_custom_inputs(custom, cfg):
    """VTS 커스텀 입력 중 VBridger(또는 다른 트래킹 플러그인) 값을 골라요. 이 도구가 만든 꼬리·귀 값은 빼요
    (자기 출력을 다시 입력으로 배우면 안 돼요)."""
    own = own_param_names(cfg)
    me = plugin_ids(cfg["vts"])[0]
    cand = [p for p in custom if p.get("name") and p["name"] not in own and p.get("addedBy", "") != me]
    want = str(cfg["input"].get("vbridger_added_by", "auto") or "").strip().lower()
    if want in ("", "*", "all"):
        return cand
    if want == "auto":
        vb = [p for p in cand if "vbridger" in str(p.get("addedBy", "")).lower()]
        return vb or cand
    return [p for p in cand if want in str(p.get("addedBy", "")).lower()]


class VBridgerSource(VTSSource):
    """VBridger가 VTS에 만든 커스텀 입력을 받아요. 아이폰은 VBridger에 직접 연결되고 VTS 자체 트래킹은
    보통 꺼져 있어서, '얼굴 있음'은 VTS 대신 값이 움직이는지로 판단해요."""
    kind = "vbridger"

    def __init__(self, cfg, names=None):
        self.cfg = cfg
        self.norm = bool(cfg["input"].get("vbridger_normalize", True))
        self.still = max(0.2, float(cfg["input"].get("vbridger_still_sec", 1.0)))
        self.ranges, self.defaults, self.prev, self.warned = {}, {}, None, False
        self._snap_t, self._vts_found, self._is_moving = 0.0, None, None
        self.last_change = time.monotonic()
        self.client = VTSClient(cfg["vts"], role="입력")
        try:
            self._setup(cfg, names)
        except Exception:
            self.client.close()
            raise

    def _setup(self, cfg, names):
        self.client.authenticate()
        self.interval = 1.0 / max(1.0, min(float(cfg["input"].get("vts_fps", 30)), 50.0))
        self.last = 0.0
        avail = self._fetch()
        if not avail:
            raise AppError("VTS에서 VBridger 값을 찾지 못했어요.\n"
                           "1. VBridger에서 'Connect'를 누르고 VTS에서 플러그인을 '허용'했는지\n"
                           "2. VBridger에서 'Start Sending'을 눌렀는지\n"
                           "3. VTS의 'Start API'가 켜져 있는지 확인하세요.")
        self.names = list(names) if names else sorted(avail)
        missing = [n for n in self.names if n not in avail]
        if names and len(missing) * 2 >= len(self.names):
            raise AppError(f"VBridger 출력 이름이 학습할 때와 많이 달라요 (없음 {len(missing)}/{len(self.names)}개: "
                           f"{missing[:5]}{' …' if len(missing) > 5 else ''}).\n"
                           "VBridger 설정 파일을 바꿨다면 지금 설정으로 다시 녹화하고 학습해 주세요.")
        if missing:
            log(f"[경고] VBridger에 없는 값은 0으로 처리해요: {missing[:8]}{' …' if len(missing) > 8 else ''} "
                "(VBridger 설정 파일을 바꿨나요?)")
        self.values = avail
        log(f"[안내] VBridger 입력 {len(self.names)}개: " + ", ".join(
            f"{n}({self.ranges[n][0]:g}~{self.ranges[n][1]:g})" for n in self.names[:15] if n in self.ranges)
            + (" …" if len(self.names) > 15 else "")
            + (f"  · 만든 곳: {sorted({r[2] for r in self.ranges.values()})}" if self.ranges else ""))
        if not any("vbridger" in str(r[2]).lower() for r in self.ranges.values()):
            log("[경고] 'VBridger'라는 이름의 플러그인 값을 못 찾아서 다른 플러그인 값을 쓰고 있어요. "
                "VBridger가 아니라면 VBridger를 켠 뒤 다시 시작하거나, 고급 설정의 input.vbridger_added_by에 "
                "플러그인 이름을 넣어 주세요.")

    def _fetch(self):
        d = self.client.request("InputParameterListRequest")
        self.defaults = {p["name"]: float(p.get("value", 0.0)) for p in d.get("defaultParameters", [])}
        out = {}
        for p in select_custom_inputs(d.get("customParameters", []), self.cfg):
            v = float(p.get("value", 0.0))
            lo, hi = float(p.get("min", 0.0)), float(p.get("max", 1.0))
            self.ranges[p["name"]] = (lo, hi, p.get("addedBy", ""))
            if self.norm and hi > lo:
                v =(v - lo) / (hi - lo)
            out[p["name"]] = v
        now = time.monotonic()
        if now - self._snap_t > 1.0:
            self._snap_t = now
            custom = d.get("customParameters", [])
            INPUT_SNAPSHOT.clear()
            INPUT_SNAPSHOT.update(
                source="vbridger", time=time.strftime("%H:%M:%S"), vts_found=self._vts_found, moving=self._is_moving,
                custom=[(p.get("name"), p.get("addedBy", "")) for p in custom],
                values=[(p["name"], float(p.get("value", 0.0)), float(p.get("min", 0.0)), float(p.get("max", 1.0)),
                         out.get(p["name"], 0.0)) for p in select_custom_inputs(custom, self.cfg)])
        return out

    def _moving(self, now):
        cur = self.values
        if self.prev is None or any(abs(cur.get(k, 0.0) - v) > 1e-6 for k, v in self.prev.items()) \
                or set(cur) != set(self.prev):
            self.last_change = now
        self.prev = dict(cur)
        return now - self.last_change < self.still

    def read(self):
        wait = self.interval - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        try:
            self.values = self._fetch()
            try:
                vts_found = bool(self.client.request("FaceFoundRequest").get("found", False))
            except Exception:
                vts_found = False
        except Exception as e:
            log(f"[오류] VTS 입력 연결이 끊겼어요: {e}")
            return None, None
        moving = self._moving(self.last)
        self._vts_found, self._is_moving = vts_found, moving
        found = moving or (vts_found and bool(self.values))
        if not found and not self.warned:
            log(f"[경고] VBridger 값이 {self.still:g}초 넘게 그대로예요. 얼굴이 아이폰 화면 안에 있는지, "
                "VBridger에서 'Start Sending'이 켜져 있는지 확인하세요.")
        self.warned = not found
        glyph = dict(self.defaults)
        glyph.update({k: v for k, v in self.values.items() if k in GLYPH_KEYS})
        img = draw_face_glyph(glyph, found)
        if not found:
            return img, None
        return img, [self.values.get(n, 0.0) for n in self.names]


# 얼굴 그림에 쓰는 이름 (VBridger 출력 이름이 같으면 그 값으로 그려요)
GLYPH_KEYS = {"FaceAngleX", "FaceAngleY", "CheekPuff", "Brows", "EyeOpenLeft", "EyeOpenRight", "BrowLeftY",
              "BrowRightY", "EyeLeftX", "EyeLeftY", "EyeRightX", "EyeRightY", "MouthOpen", "MouthSmile", "MouthX"}

SOURCES = {"webcam": WebcamSource, "vts": VTSSource, "vbridger": VBridgerSource}
SOURCE_FACTORY = None  # 테스트에서 가짜 입력을 끼우기 위한 자리


def open_source(cfg, names=None):
    kind = cfg["input"]["source"]
    if SOURCE_FACTORY:
        return SOURCE_FACTORY(cfg, names)
    return SOURCES[kind](cfg, names)


def draw_face_glyph(v, found=True, size=(320, 240)):
    """VTS 트래킹 값으로 간단한 얼굴 그림을 그려요 (VTS 입력일 때 화면·썸네일용)."""
    import cv2
    import numpy as np
    W, H = size
    img = np.full((H, W, 3), (42, 38, 36), np.uint8)
    if not found:
        cv2.putText(img, "NO FACE", (W // 2 - 60, H // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (90, 90, 230), 2)
        return img
    g = lambda k, d=0.0: float(v.get(k, d))
    cx = W // 2 - int(g("FaceAngleX") * 1.5)
    cy = H // 2 + int(g("FaceAngleY") * 1.2)
    skin, line = (196, 214, 238), (60, 60, 70)
    cv2.ellipse(img, (cx, cy), (78, 92), 0, 0, 360, skin, -1)
    cheek = g("CheekPuff")
    if cheek > 0.05:
        for sx in (-1, 1):
            cv2.circle(img, (cx + sx * 48, cy + 22), int(10 + 14 * cheek), (170, 170, 240), -1)
    brows = g("Brows", 0.5)
    for sx, eo, by in ((-1, g("EyeOpenLeft", 1), g("BrowLeftY", brows)), (1, g("EyeOpenRight", 1), g("BrowRightY", brows))):
        ex, ey = cx + sx * 30, cy - 18
        h = max(1, int(12 * min(max(eo, 0), 1.2)))
        cv2.ellipse(img, (ex, ey), (12, h), 0, 0, 360, (250, 250, 250), -1)
        cv2.ellipse(img, (ex, ey), (12, h), 0, 0, 360, line, 2)
        if h > 3:
            px = ex + int(g("EyeRightX" if sx > 0 else "EyeLeftX") * 6)
            py = ey - int(g("EyeRightY" if sx > 0 else "EyeLeftY") * 4)
            cv2.circle(img, (px, py), max(2, min(h, 6)), line, -1)
        yb = ey - 22 - int((by - 0.5) * 20)
        cv2.line(img, (ex - 13, yb), (ex + 13, yb), line, 3)
    mo, sm = min(max(g("MouthOpen"), 0), 1), g("MouthSmile", 0.5)
    mx = cx + int(g("MouthX") * 10)
    my = cy + 42
    curve = int((sm - 0.5) * 24)
    pts = np.array([(mx - 26, my - curve // 2), (mx, my + curve), (mx + 26, my - curve // 2)], np.int32)
    if mo > 0.08:
        cv2.ellipse(img, (mx, my + curve // 2), (22, int(4 + 22 * mo)), 0, 0, 360, (60, 40, 120), -1)
    cv2.polylines(img, [pts], False, line, 3)
    if g("TongueOut") > 0.3:
        cv2.ellipse(img, (mx, my + 14), (10, 9), 0, 0, 360, (110, 110, 235), -1)
    roll = g("FaceAngleZ")
    if abs(roll) > 0.5:
        M = cv2.getRotationMatrix2D((cx, cy), roll, 1.0)
        img = cv2.warpAffine(img, M, (W, H), borderValue=(42, 38, 36))
    return img


# ----------------------------------------------------------------------------
# 학습 데이터 파일: label, segment, 입력값들 (헤더에 입력값 이름이 들어가요)
# ----------------------------------------------------------------------------
def samples_header_names():
    if not DATA_PATH or not DATA_PATH.exists():
        return None
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        head = next(csv.reader(f), None)
    if not head:
        return None
    return head[2:] if head[:2] == ["label", "segment"] else head[1:]


def migrate_old_csv():
    """v1 형식(segment 열 없음)이면 같은 레이블이 연속된 구간을 segment로 변환."""
    if not DATA_PATH.exists():
        return
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0][:2] == ["label", "segment"]:
        return
    seg, prev, out = 0, None, [["label", "segment"] + rows[0][1:]]
    for r in rows[1:]:
        if r[0] != prev:
            seg, prev = seg + 1, r[0]
        out.append([r[0], str(seg)] + r[1:])
    with open(DATA_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(out)
    log("[안내] 기존 녹화 데이터를 새 형식으로 변환했어요.")


def load_segments():
    """([(label, frames ndarray), ...], 입력값 이름들) 녹화 순서대로."""
    import numpy as np
    if not DATA_PATH.exists():
        raise AppError("녹화 데이터가 없어요. 먼저 [표정 녹화]를 하세요.")
    migrate_old_csv()
    names = samples_header_names()
    segs, order = {}, []
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["label"], row["segment"])
            if key not in segs:
                segs[key] = []
                order.append(key)
            segs[key].append([float(row[n]) for n in names])
    return [(k[0], np.array(segs[k])) for k in order], names


def delete_samples(labels):
    """samples.csv에서 해당 레이블 행을 지워요 (다시 녹화·정리용). 반환: 지운 행 수"""
    labels = set(labels)
    if not labels or not DATA_PATH or not DATA_PATH.exists():
        return 0
    migrate_old_csv()
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    keep = [rows[0]] + [r for r in rows[1:] if r and r[0] not in labels]
    removed = len(rows) - len(keep)
    with open(DATA_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(keep)
    return removed


def rename_samples(old, new):
    """레이블 이름을 바꾸면 녹화 데이터의 이름도 같이 바꿔요."""
    if old == new or not DATA_PATH or not DATA_PATH.exists():
        return 0
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    n = 0
    for r in rows[1:]:
        if r and r[0] == old:
            r[0] = new; n += 1
    with open(DATA_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return n


def sample_counts():
    counts = {}
    if DATA_PATH and DATA_PATH.exists():
        with open(DATA_PATH, newline="", encoding="utf-8") as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                if row:
                    counts[row[0]] = counts.get(row[0], 0) + 1
    return counts


# ----------------------------------------------------------------------------
# 학습
# ----------------------------------------------------------------------------
def mix_with_talking(expr_frames, talk_frames, rng, idx):
    """표정 프레임의 '말하는 입' 값을 talking 프레임으로 바꿔 '말하면서 그 표정' 샘플 생성."""
    n, m = len(expr_frames), len(talk_frames)
    start = rng.randrange(m)
    talk_seq = talk_frames[[(start + i) % m for i in range(n)]]
    out = expr_frames.copy()
    out[:, idx] = talk_seq[:, idx]
    return out


SPEECH_KEYWORDS = ("jaw", "mouthopen", "voice", "funnel", "pucker", "lowerdown", "upperup",
                   "mouthroll", "shrug", "mouthpress", "mouthclose", "mouthx")


def speech_indices(names):
    """말할 때 움직이는 값의 위치. VBridger 출력은 이름이 사용자마다 달라서 키워드로 찾아요."""
    if SOURCE == "vbridger":
        return [i for i, n in enumerate(names)
                if n in SPEECH_NAMES or any(k in n.lower() for k in SPEECH_KEYWORDS)]
    return [i for i, n in enumerate(names) if n in SPEECH_NAMES]


def build_dataset(segs, cfg, w, mix, rng, names):
    """segments → (X, y, is_mixed). seg = (label, F) 또는 (label, F, keep_from)."""
    import numpy as np
    talk = cfg["talking_label"]
    mixable = {l["name"] for l in cfg["labels"] if l.get("allow_talking")}
    idx = speech_indices(names)
    segs = [(sg[0], sg[1], sg[2] if len(sg) > 2 else 0) for sg in segs]
    Xs, ys, mixed = [], [], []
    for label, F, k in segs:
        if len(F) - k <= 0:
            continue
        Xs.append(window_features(F, w)[k:]); ys += [label] * (len(F) - k); mixed += [False] * (len(F) - k)
    talk_frames = [F[k:] for l, F, k in segs if l == talk and len(F) > k]
    if mix and talk_frames and mixable and idx:
        T = np.vstack(talk_frames)
        for label, F, k in segs:
            if label in mixable and len(F) > k:
                M = mix_with_talking(F, T, rng, idx)
                Xs.append(window_features(M, w)[k:]); ys += [label] * (len(F) - k); mixed += [True] * (len(F) - k)
    if not Xs:
        return np.zeros((0, len(names) * 2)), np.array([]), np.array([], bool)
    return np.vstack(Xs), np.array(ys), np.array(mixed)


def make_classifier():
    from sklearn.ensemble import RandomForestClassifier
    return RandomForestClassifier(n_estimators=150, max_depth=16, min_samples_leaf=3,
                                  class_weight="balanced", random_state=0, n_jobs=-1)


class MultiDetector:
    """표정마다 '이 표정인가 / 아닌가'를 독립적으로 판단 (다중 레이블). 모든 표정을 한 번에 예측."""

    def __init__(self, X, y, labels):
        import numpy as np
        self.labels = [l for l in labels if 0 < (y == l).sum() < len(y)]
        if not self.labels:
            self.model = None
            return
        Y = np.stack([(y == l).astype(int) for l in self.labels], axis=1)
        self.model = make_classifier().fit(X, Y[:, 0] if Y.shape[1] == 1 else Y)
        self.model.set_params(n_jobs=1)

    def proba(self, X):
        import numpy as np
        out = self.model.predict_proba(X)
        if not isinstance(out, list):
            out = [out]
        return np.stack([o[:, 1] for o in out], axis=1)


def split_for_validation(segs, w):
    by_label = {}
    for l, F in segs:
        by_label.setdefault(l, []).append(F)
    tr, te = [], []
    for l, Fs in by_label.items():
        if len(Fs) >= 3:
            tr += [(l, F) for F in Fs[:-1]]
            te.append((l, Fs[-1]))
            continue
        for F in Fs:
            cut = int(len(F) * 0.8)
            if len(F) - cut > w // 2 + 5:
                tr.append((l, F[:cut]))
                te.append((l, F, cut + w // 2))
            else:
                tr.append((l, F))
    return tr, te


def train_model(cfg):
    """학습하고 모델을 저장해요. 반환: {"counts", "rows"(검증 표), "labels"}"""
    import joblib
    w = int(cfg["detection"]["window_frames"])
    mix = bool(cfg["train"]["mix_talking"])
    talk = cfg["talking_label"]
    rng = random.Random(0)
    segs, names = load_segments()
    labels = detected_labels(cfg)
    mixable = {l["name"] for l in cfg["labels"] if l.get("allow_talking")}

    totals = {}
    for l, F in segs:
        totals[l] = totals.get(l, 0) + len(F)
    log(f"입력: {SOURCE} ({len(names)}개 값)")
    log("레이블별 샘플 수:")
    for l, n in sorted(totals.items()):
        warn = "  ← 너무 적어요 (150개 이상 권장)" if n < 150 else ""
        tag = " (감지 대상)" if l in labels else " (반례로만 사용)"
        log(f"  {l:>16}: {n}{tag}{warn}")
    missing = [l for l in labels if l not in totals]
    if missing:
        log(f"[경고] 녹화되지 않아 학습에서 빠지는 레이블: {missing}")
    if mix and mixable and talk not in totals:
        log(f"[경고] '{talk}' 녹화가 없어서 '말하면서 표정' 합성 데이터를 만들 수 없어요.")

    rows = []
    tr, te = split_for_validation(segs, w)
    Xtr, ytr, _ = build_dataset(tr, cfg, w, mix, rng, names)
    Xte, yte, mte = build_dataset(te, cfg, w, mix, rng, names)
    if len(Xte) and len(Xtr):
        dets = MultiDetector(Xtr, ytr, labels)
        if dets.labels:
            log("\n검증 결과 (학습에 안 쓴 구간으로 평가, 기준 확률 0.5)")
            log(f"  {'표정':>14} | {'잡아냄':>6} | {'말하며 잡아냄':>8} | {'talking 오발동':>9} | {'기타 오발동':>7}")
            P = dets.proba(Xte)
            for j, lab in enumerate(dets.labels):
                p = P[:, j] >= 0.5
                pos, posm = (yte == lab) & ~mte, (yte == lab) & mte
                negt, nego = (yte == talk), (yte != lab) & (yte != talk)
                val = lambda m: float(p[m].mean()) if m.any() else None
                row = {"label": lab, "recall": val(pos), "recall_talking": val(posm),
                       "fp_talking": val(negt), "fp_other": val(nego)}
                rows.append(row)
                f = lambda x: f"{x * 100:5.0f}%" if x is not None else "    -"
                log(f"  {lab:>14} | {f(row['recall']):>6} | {f(row['recall_talking']):>10} | "
                    f"{f(row['fp_talking']):>12} | {f(row['fp_other']):>9}")
            log("  · 잡아냄은 높을수록, 오발동은 낮을수록 좋아요.")

    X, y, _ = build_dataset(segs, cfg, w, mix, rng, names)
    dets = MultiDetector(X, y, labels)
    if not dets.labels:
        raise AppError("학습할 수 있는 표정이 없어요. 감지할 표정과 neutral을 모두 녹화했는지 확인하세요.")
    SRC_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump({"version": MODEL_VERSION, "detectors": dets, "features": names,
                 "window": w, "source": SOURCE}, MODEL_PATH)
    log(f"\n모델 저장 완료 ({len(dets.labels)}개 표정) → {MODEL_PATH}")
    return {"counts": totals, "rows": rows, "labels": dets.labels}


def load_model():
    import joblib
    if not MODEL_PATH.exists():
        raise AppError(f"학습된 모델이 없어요 ({SOURCE} 입력). 먼저 [학습]을 하세요.")
    bundle = joblib.load(MODEL_PATH)
    if bundle.get("version") != MODEL_VERSION or bundle.get("source") != SOURCE:
        raise AppError("이전 버전 모델이에요. [학습]을 다시 하세요. (녹화 데이터는 그대로 쓸 수 있어요)")
    return bundle


def predict_all(dets, x):
    import numpy as np
    p = dets.proba(np.asarray(x)[None, :])[0]
    return dict(zip(dets.labels, map(float, p)))


# ----------------------------------------------------------------------------
# 감지 → on/off 판단 (그룹별, 오발동 방지)
# ----------------------------------------------------------------------------
class TriggerEngine:
    """그룹마다 하나만 켜짐, 히스테리시스·연속 프레임·최소 유지 시간. blocked 그룹은 건너뜀."""

    def __init__(self, label_groups, det):
        self.groups = {}
        for lab, g in label_groups.items():
            self.groups.setdefault(g, []).append(lab)
        self.labels = list(label_groups)
        self.on_th, self.off_th = det["on_threshold"], det["off_threshold"]
        self.hold = det["hold_frames"]
        self.min_active = det["min_active_sec"]
        self.alpha = det["smoothing"]
        self.probs = {l: 0.0 for l in self.labels}
        self.active = {g: None for g in self.groups}
        self.since = {g: 0.0 for g in self.groups}
        self.off_count = {g: 0 for g in self.groups}
        self.on_count = {l: 0 for l in self.labels}

    def group_of(self, label):
        for g, m in self.groups.items():
            if label in m:
                return g
        return None

    def active_labels(self):
        return [l for l in self.active.values() if l]

    def update(self, raw, now=None, blocked=()):
        now = time.monotonic() if now is None else now
        raw = raw or {}
        a = self.alpha
        for l in self.labels:
            self.probs[l] = a * raw.get(l, 0.0) + (1 - a) * self.probs[l]
        events = []
        for g, members in self.groups.items():
            if g in blocked:
                for l in members:
                    self.on_count[l] = 0
                continue
            cur = self.active[g]
            if cur is None:
                for l in members:
                    self.on_count[l] = self.on_count[l] + 1 if self.probs[l] >= self.on_th else 0
                ready = [l for l in members if self.on_count[l] >= self.hold]
                if ready:
                    best = max(ready, key=lambda l: self.probs[l])
                    self.active[g], self.since[g], self.off_count[g] = best, now, 0
                    for l in members:
                        self.on_count[l] = 0
                    events.append(("on", best))
            else:
                self.off_count[g] = self.off_count[g] + 1 if self.probs[cur] < self.off_th else 0
                if self.off_count[g] >= self.hold and now - self.since[g] >= self.min_active:
                    self.active[g] = None
                    events.append(("off", cur))
        return events

    def forget(self, g):
        """명령 없이 '켜져 있음' 기록만 지움 (사용자가 직접 바꾼 경우)."""
        self.active[g] = None
        for l in self.groups.get(g, []):
            self.on_count[l] = 0

    def release_all(self):
        out = [("off", l) for l in self.active_labels()]
        self.active = {g: None for g in self.groups}
        return out


# ----------------------------------------------------------------------------
# 파라미터 연속 제어 (motions)
# ----------------------------------------------------------------------------
PARAM_NAME_RE = re.compile(r"^[A-Za-z0-9]{4,32}$")


def motion_drivers(mc):
    d = mc.get("driven_by", [])
    return [d] if isinstance(d, str) else list(d)


def is_input_driver(d):
    return d.startswith("bs:") or d.startswith("in:")


def validate_motions(cfg, names=None):
    """오류는 AppError, 지금 입력에 없는 값은 경고만 (그 입력은 0으로 처리)."""
    errs, warns = [], []
    labels = {l["name"] for l in cfg["labels"]}
    for i, mc in enumerate(cfg.get("motions", [])):
        name = f"motions[{i}] ({mc.get('param', '?')})"
        if not PARAM_NAME_RE.match(str(mc.get("param", ""))):
            errs.append(f"{name}: param 이름은 영문·숫자만 4~32자여야 해요 (VTS 규칙).")
        if mc.get("type") not in ("wag", "level"):
            errs.append(f"{name}: type은 \"wag\" 또는 \"level\"이어야 해요.")
        if not motion_drivers(mc):
            errs.append(f"{name}: driven_by가 비어 있어요.")
        for d in motion_drivers(mc):
            if is_input_driver(d):
                if names is not None and d[3:] not in names:
                    warns.append(f"{name}: 입력값 '{d[3:]}'이 지금 입력({SOURCE})에 없어요 → 0으로 처리")
            elif d not in labels:
                warns.append(f"{name}: 레이블 '{d}'가 labels에 없어요 → 0으로 처리")
    if errs:
        raise AppError("config.json의 motions 설정:\n  " + "\n  ".join(errs))
    for w in warns:
        log(f"[경고] {w}")
    return warns


# 웹캠 전용 값(bs:) → 비슷한 VTS 기본 입력값.  VTS값 ≈ base + k × 웹캠값 (대략적인 대응이라 범위는 조정 가능)
BS_TO_VTS = {
    "eyeWideLeft": ("EyeOpenLeft", 0.85, 0.3), "eyeWideRight": ("EyeOpenRight", 0.85, 0.3),
    "eyeBlinkLeft": ("EyeOpenLeft", 1.0, -1.0), "eyeBlinkRight": ("EyeOpenRight", 1.0, -1.0),
    "eyeSquintLeft": ("EyeOpenLeft", 1.0, -0.5), "eyeSquintRight": ("EyeOpenRight", 1.0, -0.5),
    "jawOpen": ("MouthOpen", 0.0, 1.0),
    "mouthSmileLeft": ("MouthSmile", 0.5, 0.5), "mouthSmileRight": ("MouthSmile", 0.5, 0.5),
    "mouthFrownLeft": ("MouthSmile", 0.5, -0.5), "mouthFrownRight": ("MouthSmile", 0.5, -0.5),
    "browInnerUp": ("Brows", 0.5, 0.5), "browOuterUpLeft": ("BrowLeftY", 0.5, 0.5),
    "browOuterUpRight": ("BrowRightY", 0.5, 0.5),
    "browDownLeft": ("BrowLeftY", 0.5, -0.5), "browDownRight": ("BrowRightY", 0.5, -0.5),
    "cheekPuff": ("CheekPuff", 0.0, 1.0), "tongueOut": ("TongueOut", 0.0, 1.0),
    "mouthLeft": ("MouthX", 0.0, -1.0), "mouthRight": ("MouthX", 0.0, 1.0),
}


def adapt_motions(motions, source=None, names=None):
    """웹캠이 아닌 입력에서 웹캠 전용 값(bs:이름)을 쓰는 움직임을 그 입력의 값(in:이름)으로 바꿔요.
    VBridger: 같은 이름(대소문자 무시)의 출력이 있으면 그대로, 없으면 VTS 이름으로.
    반환: (바뀐 motions, 안내 문구 목록). 원본은 건드리지 않아요."""
    import copy as _copy
    source = source or SOURCE
    out, notes = [], []
    if source == "webcam":
        return _copy.deepcopy(motions), notes
    low = {n.lower(): n for n in (names or [])}
    for mc in motions:
        mc = _copy.deepcopy(mc)
        # "in:eyeWideLeft"처럼 in:으로 적은 웹캠 값도 웹캠 전용으로 봐요
        drv = ["bs:" + d[3:] if d.startswith("in:") and d[3:] in BLENDSHAPE_NAMES else d for d in motion_drivers(mc)]
        if not any(d.startswith("bs:") for d in drv):
            out.append(mc); continue
        lo, hi = mc.get("input", [0.0, 1.0])
        new, rng, skipped, used_f = [], None, [], None
        for d in drv:
            if not d.startswith("bs:"):
                new.append(d); continue
            bs = d[3:]
            if source == "vbridger" and bs.lower() in low:
                f, target = (0.0, 1.0), low[bs.lower()]
            elif bs in BS_TO_VTS:
                target, base, k = BS_TO_VTS[bs]
                f = (base, k)
                if names is not None and target not in names and target.lower() in low:
                    target = low[target.lower()]
            else:
                skipped.append(bs); continue
            if used_f is not None and f != used_f:
                skipped.append(bs); continue
            used_f = f
            if f"in:{target}" not in new:
                new.append(f"in:{target}")
        if used_f is not None:
            b, k = used_f
            rng = [round(b + k * lo, 3), round(b + k * hi, 3)]
            mc["input"] = rng
        if not new:
            notes.append(f"{mc.get('param')}: 웹캠 전용 값 {skipped}에 맞는 값이 없어요. 표정이나 다른 얼굴 값으로 골라 주세요.")
            out.append(mc); continue
        mc["driven_by"] = new[0] if len(new) == 1 else new
        notes.append(f"{mc.get('param')}: 웹캠 값 {[d[3:] for d in drv if d.startswith('bs:')]} → "
                     f"{[d[3:] for d in new if d.startswith('in:')]}"
                     + (f" (범위 {rng[0]:g}~{rng[1]:g})" if rng else "")
                     + (f", 대응 없음: {skipped}" if skipped else ""))
        out.append(mc)
    return out, notes


def detected_labels(cfg):
    """감지 모델을 학습할 레이블: on/off action이 있거나, motions의 입력으로 쓰이는 레이블."""
    used = {d for mc in cfg.get("motions", []) for d in motion_drivers(mc) if not is_input_driver(d)}
    return [l["name"] for l in cfg["labels"] if l.get("action") or l["name"] in used]


def trigger_labels(cfg, params_only=False):
    if params_only or not cfg.get("triggers_enabled", True):
        return []
    return [l["name"] for l in cfg["labels"] if l.get("action") and l.get("trigger", True)]


def _lerp(a, b, t):
    return a + (b - a) * t


class MotionEngine:
    """wag(흔들기)·level(값 하나)·idle(감정 없을 때 랜덤 살랑임). 입력: 레이블 확률, "bs:/in:입력값"."""

    def __init__(self, motions, seed=None):
        self.rng = random.Random(seed)
        self.items = []
        for mc in motions:
            st = {"cfg": mc, "drivers": motion_drivers(mc), "env": 0.0, "drive": 0.0,
                  "phase": self.rng.random() * 2 * math.pi, "value": 0.0}
            idle = mc.get("idle")
            if idle:
                st.update(idle_next=self.rng.uniform(*idle.get("every", [5, 12])), idle_start=None, idle_phase=0.0)
            self.items.append(st)
        self.t = 0.0

    def ranges(self):
        out = {}
        for st in self.items:
            mc = st["cfg"]
            if mc["type"] == "wag":
                amp = max(abs(a) for a in mc.get("amplitude", [0, 30]))
                amp += abs(mc.get("idle", {}).get("amplitude", 0)) if mc.get("idle") else 0
                c = mc.get("center", 0)
                lo, hi, dv = c - amp, c + amp, c
            else:
                r = mc.get("range", [0, 1])
                lo, hi, dv = min(r), max(r), r[0]
            a, b, d = out.get(mc["param"], (0, 0, 0))
            out[mc["param"]] = (a + lo, b + hi, d + dv)
        return out

    def _drive(self, st, probs, inputs):
        v = 0.0
        for d in st["drivers"]:
            v = max(v, inputs.get(d[3:], 0.0) if is_input_driver(d) else probs.get(d, 0.0))
        lo, hi = st["cfg"].get("input", [0.0, 1.0])
        return min(1.0, max(0.0, (v - lo) / (hi - lo))) if hi != lo else float(v >= hi)

    def update(self, probs, inputs, dt, active=True):
        self.t += dt
        out = {}
        for st in self.items:
            mc = st["cfg"]
            d = self._drive(st, probs or {}, inputs or {}) if active else 0.0
            st["drive"] = d
            tau = mc.get("attack", 0.15) if d > st["env"] else mc.get("release", 0.8)
            st["env"] += (d - st["env"]) * (1 - math.exp(-dt / tau)) if tau > 0 else (d - st["env"])
            e = st["env"]
            if mc["type"] == "wag":
                a0, a1 = mc.get("amplitude", [0, 30])
                s0, s1 = mc.get("speed_hz", [1.0, 3.0])
                st["phase"] = (st["phase"] + 2 * math.pi * _lerp(s0, s1, e) * dt) % (2 * math.pi)
                v = mc.get("center", 0) + _lerp(a0, a1, e) * math.sin(st["phase"])
                idle = mc.get("idle")
                if idle and active:
                    if st["idle_start"] is None and self.t >= st["idle_next"] and e < idle.get("below", 0.1):
                        st["idle_start"] = self.t
                    if st["idle_start"] is not None:
                        k = (self.t - st["idle_start"]) / idle.get("duration", 1.5)
                        if k >= 1:
                            st["idle_start"] = None
                            st["idle_next"] = self.t + self.rng.uniform(*idle.get("every", [5, 12]))
                        else:
                            st["idle_phase"] += 2 * math.pi * idle.get("speed_hz", 1.5) * dt
                            v += idle.get("amplitude", 8) * math.sin(math.pi * k) * math.sin(st["idle_phase"])
            else:
                r = mc.get("range", [0, 1])
                v = _lerp(r[0], r[1], e)
            st["value"] = v
            out[mc["param"]] = out.get(mc["param"], 0.0) + v
        return out


# ----------------------------------------------------------------------------
# VTube Studio API
# ----------------------------------------------------------------------------
class VTSError(Exception):
    pass


class VTSClient:
    def __init__(self, vcfg, role="제어"):
        import websocket
        self.vcfg = vcfg
        self.role = role
        self.events = []
        self.lock = threading.Lock()
        url = f"ws://{vcfg['host']}:{vcfg['port']}"
        try:
            self.ws = websocket.create_connection(url, timeout=10)
        except Exception as e:
            raise AppError(f"VTube Studio({url})에 연결할 수 없어요: {e}\n"
                           "VTS 설정 → 'Start API (allow plugins)'가 켜져 있는지, 포트가 맞는지 확인하세요.")

    def _take(self, msg):
        if str(msg.get("messageType", "")).endswith("Event"):
            self.events.append(msg)

    def request(self, msg_type, data=None, timeout=10):
        rid = uuid.uuid4().hex[:16]
        msg = {"apiName": "VTubeStudioPublicAPI", "apiVersion": "1.0", "requestID": rid, "messageType": msg_type}
        if data is not None:
            msg["data"] = data
        with self.lock:
            self.ws.settimeout(timeout)
            self.ws.send(json.dumps(msg))
            while True:
                resp = json.loads(self.ws.recv())
                if resp.get("requestID") == rid:
                    break
                self._take(resp)  # 기다리는 동안 들어온 이벤트는 보관
        if resp.get("messageType") == "APIError":
            raise VTSError(resp.get("data", {}).get("message", "알 수 없는 오류"))
        return resp.get("data", {})

    def poll_events(self):
        """기다리지 않고, 쌓인 이벤트를 꺼내요."""
        with self.lock:
            try:
                while True:
                    r, _, _ = select.select([self.ws.sock], [], [], 0)
                    if not r:
                        break
                    self._take(json.loads(self.ws.recv()))
            except Exception:
                pass
            out, self.events = self.events, []
        return out

    def subscribe(self, event_name, config=None):
        return self.request("EventSubscriptionRequest",
                            {"eventName": event_name, "subscribe": True, "config": config or {}})

    def _ids(self):
        return plugin_ids(self.vcfg)

    def _auth(self, token):
        name, dev = self._ids()
        d = self.request("AuthenticationRequest", {
            "pluginName": name, "pluginDeveloper": dev, "authenticationToken": token})
        return bool(d.get("authenticated"))

    def authenticate(self):
        if TOKEN_PATH.exists() and self._auth(TOKEN_PATH.read_text().strip()):
            return
        log("[안내] VTube Studio에 뜬 플러그인 허용 팝업에서 'Allow'를 눌러주세요...")
        name, dev = self._ids()
        d = self.request("AuthenticationTokenRequest", {"pluginName": name, "pluginDeveloper": dev}, timeout=180)
        token = d["authenticationToken"]
        DATA_ROOT.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(token)
        if not self._auth(token):
            raise AppError("VTS 인증에 실패했어요. 팝업에서 허용했는지 확인하세요.")
        log("[안내] VTS 인증 완료 (토큰 저장됨, 다음부터는 팝업 없음)")

    def hotkeys(self):
        return self.request("HotkeysInCurrentModelRequest", {}).get("availableHotkeys", [])

    def expressions(self):
        return self.request("ExpressionStateRequest", {"details": False}).get("expressions", [])

    def trigger_hotkey(self, hotkey_id):
        self.request("HotkeyTriggerRequest", {"hotkeyID": hotkey_id})

    def create_parameter(self, name, lo, hi, default, explanation=""):
        self.request("ParameterCreationRequest", {
            "parameterName": name, "explanation": explanation or "VTS Auto Expression",
            "min": lo, "max": hi, "defaultValue": default})

    def inject(self, values):
        """VTS는 1초 넘게 값이 안 오면 원래대로 돌려요 → 매 프레임 보내요."""
        if values:
            self.request("InjectParameterDataRequest", {
                "faceFound": False, "mode": "set",
                "parameterValues": [{"id": k, "value": float(v)} for k, v in values.items()]})

    def set_expression(self, file, active, fade=0.25):
        self.request("ExpressionActivationRequest", {"expressionFile": file, "active": active, "fadeTime": fade})

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


class ActionRunner:
    """레이블 on/off를 VTS 명령으로. guard가 있으면 '도구가 보낸 명령'을 알려줘요."""

    def __init__(self, cfg, vts, guard=None):
        self.vts = vts
        self.guard = guard
        self.actions = {}
        for l in cfg["labels"]:
            a = l.get("action")
            if a:
                self.actions[l["name"]] = a if isinstance(a, list) else [a]
        self.hotkey_ids = {}
        if vts:
            hk = vts.hotkeys()
            by_name = {h["name"]: h["hotkeyID"] for h in hk}
            ids = {h["hotkeyID"] for h in hk}
            files = {e["file"] for e in vts.expressions()}
            for label, acts in self.actions.items():
                for act in acts:
                    if act["type"] == "hotkey":
                        ref = act.get("name") or act.get("id")
                        hid = by_name.get(ref, ref if ref in ids else None)
                        if hid is None:
                            log(f"[경고] '{label}'의 핫키 '{ref}'가 현재 모델에 없어요. [VTS 목록]에서 이름을 확인하세요.")
                        self.hotkey_ids[(label, ref)] = hid
                    elif act["type"] == "expression" and act["file"] not in files:
                        log(f"[경고] '{label}'의 표정 파일 '{act['file']}'이 현재 모델에 없어요.")

    def files_of(self, label):
        return [a["file"] for a in self.actions.get(label, []) if a["type"] == "expression"]

    def hotkeys_of(self, label):
        return [self.hotkey_ids.get((label, a.get("name") or a.get("id")))
                for a in self.actions.get(label, []) if a["type"] == "hotkey"]

    def fire(self, event, label):
        acts = self.actions.get(label)
        if not acts:
            return
        log(f"{time.strftime('%H:%M:%S')}  {'▶ ON ' if event == 'on' else '■ OFF'}  {label}")
        if not self.vts:
            return
        for act in acts:
            try:
                if act["type"] == "expression":
                    if self.guard:
                        self.guard.note_expression(act["file"], event == "on")
                    self.vts.set_expression(act["file"], event == "on", act.get("fade", 0.25))
                elif act["type"] == "hotkey":
                    hid = self.hotkey_ids.get((label, act.get("name") or act.get("id")))
                    if hid and (event == "on" or act.get("toggle_off", True)):
                        if self.guard:
                            self.guard.note_hotkey(hid)
                        self.vts.trigger_hotkey(hid)
            except Exception as e:
                log(f"[경고] VTS 명령 실패 ({label}): {e}")


# ----------------------------------------------------------------------------
# 수동 조작 감지: 사용자가 VTS 핫키·표정을 직접 바꾸면 그 그룹은 자동 제어를 잠시 양보해요
# ----------------------------------------------------------------------------
class ManualGuard:
    """
    - VTS 'HotkeyTriggeredEvent'로 사용자가 누른 핫키를 알아채요 (도구가 보낸 건 제외).
    - 표정 상태를 주기적으로 확인해서, 도구가 바꾸지 않은 변화가 있으면 수동 조작으로 봐요.
    - 수동 조작이 있으면: 그 그룹의 자동 표정을 끄고(사용자가 건드린 표정은 그대로), hold_sec 동안 자동 제어 중지.
      사용자가 직접 켠 표정이 켜져 있는 동안은 계속 양보해요.
    """

    def __init__(self, cfg, vts, runner, engine, hotkeys=None):
        mc = cfg["manual"]
        self.vts, self.runner, self.engine, self.hotkeys = vts, runner, engine, hotkeys
        self.hold = float(mc["hold_sec"])
        self.poll_sec = float(mc["poll_sec"])
        self.file_labels, self.hk_labels = {}, {}
        for lab in engine.labels:
            for f in runner.files_of(lab):
                self.file_labels.setdefault(f, []).append(lab)
            for h in runner.hotkeys_of(lab):
                if h:
                    self.hk_labels.setdefault(h, []).append(lab)
        self.expected = {}
        self.our_hotkeys = {}
        self.user_on = set()
        self.blocked_until = {}
        self.last_logged = {}
        self.last_poll = 0.0
        self.events_ok = False
        try:
            vts.subscribe("HotkeyTriggeredEvent")
            self.events_ok = True
        except Exception as e:
            log(f"[안내] VTS 핫키 이벤트를 받을 수 없어요 ({e}). 표정 상태 확인만으로 수동 조작을 감지해요.")
        try:
            for e in vts.expressions():
                if e["file"] in self.file_labels:
                    self.expected[e["file"]] = bool(e.get("active"))
                    if e.get("active"):
                        self.user_on.add(e["file"])
        except Exception:
            pass

    def note_expression(self, file, active):
        self.expected[file] = active
        self.user_on.discard(file)

    def note_hotkey(self, hid):
        self.our_hotkeys[hid] = time.monotonic()

    def _manual(self, labels, why, now):
        groups = {self.engine.group_of(l) for l in labels} - {None}
        for g in groups:
            cur = self.engine.active.get(g)
            if cur and cur not in labels:
                self.runner.fire("off", cur)  # 우리가 켠 다른 표정은 끄고
            self.engine.forget(g)             # 사용자가 건드린 건 그대로 둬요
            self.blocked_until[g] = now + self.hold
        fresh = [g for g in groups if now - self.last_logged.get(g, -1e9) > 1.0]
        for g in groups:
            self.last_logged[g] = now
        if fresh:  # 핫키 이벤트와 표정 상태 확인이 같은 조작을 두 번 잡으면 한 번만 알려요
            log(f"{time.strftime('%H:%M:%S')}  ✋ 수동 조작 감지 ({why}) → {', '.join(sorted(groups))} 그룹 "
                f"{self.hold:.0f}초 동안 자동 제어 양보")

    def block_all(self, now=None):
        now = time.monotonic() if now is None else now
        for g in self.engine.groups:
            self.blocked_until[g] = now + self.hold

    def update(self, now=None):
        now = time.monotonic() if now is None else now
        for ev in self.vts.poll_events():
            if ev.get("messageType") != "HotkeyTriggeredEvent":
                continue
            d = ev.get("data", {})
            hid = d.get("hotkeyID")
            if d.get("hotkeyTriggeredByAPI") and now - self.our_hotkeys.get(hid, -1e9) < 1.5:
                continue  # 도구가 보낸 것
            labels = list(self.hk_labels.get(hid, [])) + list(self.file_labels.get(d.get("hotkeyFile"), []))
            if self.hotkeys and self.hotkeys.pressed_within(0.4):
                log(f"[경고] 전역 단축키와 VTS 핫키 '{d.get('hotkeyName')}'가 동시에 눌렸어요. "
                    "같은 키 조합이면 설정에서 단축키를 바꿔 주세요.")
            if labels:
                self._manual(labels, f"핫키 '{d.get('hotkeyName')}'", now)
        if now - self.last_poll >= self.poll_sec and self.file_labels:
            self.last_poll = now
            try:
                states = {e["file"]: bool(e.get("active")) for e in self.vts.expressions()}
            except Exception:
                states = {}
            for f, labs in self.file_labels.items():
                if f not in states:
                    continue
                act = states[f]
                if act != self.expected.get(f, False):
                    self.expected[f] = act
                    if act:
                        self.user_on.add(f)
                    else:
                        self.user_on.discard(f)
                    self._manual(labs, f"표정 '{f}' {'켬' if act else '끔'}", now)
        # 사용자가 켠 표정이 켜져 있는 동안은 계속 양보
        for f in self.user_on:
            for l in self.file_labels.get(f, []):
                g = self.engine.group_of(l)
                if g:
                    self.blocked_until[g] = max(self.blocked_until.get(g, 0), now + 0.5)

    def blocked(self, now=None):
        now = time.monotonic() if now is None else now
        return {g: t - now for g, t in self.blocked_until.items() if t > now}


# ----------------------------------------------------------------------------
# 전역 단축키 (창이 앞에 없어도 동작)
# ----------------------------------------------------------------------------
ACTION_NAMES = {"pause": "일시정지", "mark": "표시", "release_all": "모두 끄기", "toggle_triggers": "표정 on/off 전환"}


class GlobalHotkeys:
    ACTIONS = ("pause", "mark", "release_all", "toggle_triggers")

    def __init__(self, cfg, out_queue, actions=ACTIONS):
        self.q = out_queue
        self.listener = None
        self.last_press = 0.0
        hk = cfg["hotkeys"]
        if not hk.get("enabled", True):
            return
        combos = {}
        for a in actions:
            combo = (hk.get(a) or "").strip()
            if combo:
                combos[a] = combo
        if not combos:
            return
        try:
            from pynput import keyboard
        except Exception as e:
            log(f"[경고] 전역 단축키를 켤 수 없어요: {e}")
            return
        # pynput의 GlobalHotKeys는 프로그램이 보낸 키(Stream Deck·매크로)를 무시해서, 직접 조합을 맞춰요
        self.hks = []
        for a, combo in combos.items():
            try:
                self.hks.append(keyboard.HotKey(keyboard.HotKey.parse(combo), lambda act=a: self._fire(act)))
            except Exception:
                log(f"[경고] 단축키 형식이 잘못됐어요: {ACTION_NAMES.get(a, a)} = {combo!r} (예: <ctrl>+<alt>+<shift>+p)")

        def on_press(key, *_):
            k = self.listener.canonical(key)
            for h in self.hks:
                h.press(k)

        def on_release(key, *_):
            k = self.listener.canonical(key)
            for h in self.hks:
                h.release(k)
        try:
            self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
            self.listener.daemon = True
            self.listener.start()
            log("[안내] 전역 단축키: " + ", ".join(f"{ACTION_NAMES.get(a, a)} {c}" for a, c in combos.items()))
        except Exception as e:
            self.listener = None
            log(f"[경고] 전역 단축키를 켤 수 없어요: {e}")

    def _fire(self, action):
        self.last_press = time.monotonic()
        self.q.put(("hotkey", action))

    def pressed_within(self, sec):
        return time.monotonic() - self.last_press < sec

    def stop(self):
        if self.listener:
            try:
                self.listener.stop()
            except Exception:
                pass


# ----------------------------------------------------------------------------
# 방송 녹화 (레이블 없음)
# ----------------------------------------------------------------------------
STREAM_META = ["frame", "t", "face", "mark"]


class StreamLogger:
    def __init__(self, cfg, names):
        sc = cfg["stream"]
        self.dir = STREAMS_DIR / time.strftime("%Y%m%d_%H%M%S")
        (self.dir / "thumbs").mkdir(parents=True, exist_ok=True)
        self.f = open(self.dir / "frames.csv", "w", newline="", encoding="utf-8")
        self.w = csv.writer(self.f)
        self.w.writerow(STREAM_META + list(names))
        self.n_names = len(names)
        self.thumb_every = 1.0 / max(float(sc["thumb_fps"]), 0.1)
        self.thumb_w = int(sc["thumb_width"])
        self.last_thumb = -1e9
        self.i = 0
        self.marks = 0
        self.pending_mark = False
        self.t0 = time.monotonic()

    def mark(self):
        self.pending_mark = True
        self.marks += 1

    def elapsed_min(self):
        return (time.monotonic() - self.t0) / 60

    def log(self, frame, feat):
        t = time.monotonic() - self.t0
        m = 1 if self.pending_mark else 0
        self.pending_mark = False
        if feat is None:
            self.w.writerow([self.i, f"{t:.3f}", 0, m] + [""] * self.n_names)
        else:
            self.w.writerow([self.i, f"{t:.3f}", 1, m] + [f"{v:.4f}" for v in feat])
        if frame is not None and t - self.last_thumb >= self.thumb_every:
            import cv2
            h, w = frame.shape[:2]
            small = cv2.resize(frame, (self.thumb_w, int(h * self.thumb_w / w)))
            cv2.imwrite(str(self.dir / "thumbs" / f"{self.i}.jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 70])
            self.last_thumb = t
        self.i += 1
        if self.i % 300 == 0:
            self.f.flush()

    def close(self):
        self.f.close()
        meta = {"frames": self.i, "seconds": round(time.monotonic() - self.t0, 1), "marks": self.marks,
                "source": SOURCE}
        (self.dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        log(f"[안내] 방송 녹화 저장: {self.dir.name}  ({meta['seconds'] / 60:.1f}분, 표시 {self.marks}회)")


def list_sessions():
    """[(폴더 이름, 분, 표시 횟수)]"""
    out = []
    if STREAMS_DIR and STREAMS_DIR.exists():
        for p in sorted(STREAMS_DIR.glob("*")):
            if not (p / "frames.csv").exists():
                continue
            meta = {}
            if (p / "meta.json").exists():
                try:
                    meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
                except Exception:
                    pass
            out.append((p.name, round(meta.get("seconds", 0) / 60, 1), meta.get("marks", 0)))
    return out


# ----------------------------------------------------------------------------
# 세션: 카메라/VTS 입력을 한 프레임씩 처리 (CLI 창과 GUI가 같은 세션을 씀)
# ----------------------------------------------------------------------------
class _BaseSession:
    def __init__(self):
        self.cmds = queue.Queue()
        self.closed = False

    def command(self, name, arg=None):
        """스레드 안전: GUI 버튼·전역 단축키가 여기로 명령을 넣어요."""
        self.cmds.put((name, arg))

    def _drain(self):
        out = []
        while True:
            try:
                out.append(self.cmds.get_nowait())
            except queue.Empty:
                return out


class RecordSession(_BaseSession):
    """레이블을 정해서 녹화 (시드 데이터)."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.labels = {str(l["key"]): l["name"] for l in cfg["labels"]}
        SRC_DIR.mkdir(parents=True, exist_ok=True)
        migrate_old_csv()
        names = samples_header_names()
        self.src = open_source(cfg, names)
        self.names = self.src.names
        self.counts = sample_counts()
        for n in self.labels.values():
            self.counts.setdefault(n, 0)
        self.next_seg = 1
        new_file = not DATA_PATH.exists()
        if not new_file:
            with open(DATA_PATH, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    self.next_seg = max(self.next_seg, int(row["segment"]) + 1)
        self.f = open(DATA_PATH, "a", newline="", encoding="utf-8")
        self.w = csv.writer(self.f)
        if new_file:
            self.w.writerow(["label", "segment"] + list(self.names))
        self.recording, self.seg = None, None

    def start(self, label):
        self.command("start", label)

    def stop(self):
        self.command("stop")

    def step(self):
        for name, arg in self._drain():
            if name == "start":
                self.recording, self.seg = arg, self.next_seg
                self.next_seg += 1
                log(f"녹화 시작: {arg}")
            elif name == "stop":
                if self.recording:
                    log(f"녹화 멈춤: {self.recording} (지금까지 {self.counts.get(self.recording, 0)}개)")
                self.recording = None
            elif name == "discard":
                if self.recording == arg:
                    self.recording = None
                self.f.close()
                n = delete_samples([arg])
                self.counts[arg] = 0
                self.f = open(DATA_PATH, "a", newline="", encoding="utf-8")
                self.w = csv.writer(self.f)
                log(f"'{arg}' 녹화 {n}개를 지웠어요.")
        img, feat = self.src.read()
        if img is None:
            return None
        if self.recording and feat is not None:
            self.w.writerow([self.recording, self.seg] + [f"{v:.5f}" for v in feat])
            self.counts[self.recording] = self.counts.get(self.recording, 0) + 1
        return {"image": img, "face": feat is not None, "recording": self.recording, "counts": dict(self.counts)}

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.f.close()
        self.src.close()


class StreamSession(_BaseSession):
    """레이블 없이 방송 녹화."""

    def __init__(self, cfg, hotkeys=True):
        super().__init__()
        self.src = open_source(cfg, samples_header_names())
        self.logger = StreamLogger(cfg, self.src.names)
        self.hk = GlobalHotkeys(cfg, self.cmds, actions=("mark",)) if hotkeys else None

    def step(self):
        for name, arg in self._drain():
            if name == "mark" or (name == "hotkey" and arg == "mark"):
                self.logger.mark()
                log(f"{time.strftime('%H:%M:%S')}  ★ 표시")
        img, feat = self.src.read()
        if img is None:
            return None
        self.logger.log(img, feat)
        return {"image": img, "face": feat is not None, "minutes": self.logger.elapsed_min(),
                "marks": self.logger.marks}

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.hk:
            self.hk.stop()
        self.logger.close()
        self.src.close()


class LiveSession(_BaseSession):
    """실시간 감지 + VTS 연동 (표정 on/off, 파라미터, 수동 조작 감지, 전역 단축키, 방송 녹화)."""

    def __init__(self, cfg, dry_run=False, params_only=False, log_stream=False, hotkeys=True):
        super().__init__()
        self.cfg = cfg
        bundle = load_model()
        self.dets = bundle["detectors"]
        self.names = bundle["features"]
        motions, notes = adapt_motions(cfg.get("motions", []), SOURCE, self.names)
        for n in notes:
            log(f"[안내] {n}")
        if notes:
            cfg = dict(cfg, motions=motions)
            self.cfg = cfg
        validate_motions(cfg, self.names)
        self.trig = [l for l in trigger_labels(cfg) if l in self.dets.labels]
        groups = {l["name"]: l["group"] for l in cfg["labels"] if l["name"] in self.trig}
        missing = [l for l in detected_labels(cfg) if l not in self.dets.labels]
        if missing:
            log(f"[경고] 학습되지 않은 레이블은 감지되지 않아요: {missing}  (녹화 후 학습을 다시 하세요)")
        self.motions = MotionEngine(cfg.get("motions", []))
        self.pranges = self.motions.ranges()
        if not groups and not self.pranges:
            raise AppError("켜고 끌 표정도, 움직일 파라미터(motions)도 없어요. 설정을 확인하세요.")
        self.triggers_on = bool(groups) and not params_only
        self.engine = TriggerEngine(groups, cfg["detection"])
        self.window = OnlineWindow(bundle["window"])
        self.src = None
        self.vts = None
        self.hk = None
        self.logger = None
        try:
            self.src = open_source(cfg, self.names)
            if not dry_run:
                self.vts = VTSClient(cfg["vts"], role="제어")
                self.vts.authenticate()
                for p, (lo, hi, dv) in self.pranges.items():
                    try:
                        self.vts.create_parameter(p, lo, hi, dv)
                    except Exception as e:
                        log(f"[경고] VTS 파라미터 '{p}' 생성 실패: {e}")
                if self.pranges:
                    log(f"[안내] VTS 파라미터 준비: {', '.join(self.pranges)}  "
                        "(VTS 모델 설정에서 꼬리/귀 파라미터의 입력으로 연결하세요)")
            self.hk = GlobalHotkeys(cfg, self.cmds) if hotkeys else None
            self.runner = ActionRunner(cfg, self.vts) if groups else None
            self.guard = None
            if self.vts and self.runner and cfg["manual"].get("enabled", True):
                self.guard = ManualGuard(cfg, self.vts, self.runner, self.engine, self.hk)
                self.runner.guard = self.guard
            self.logger = StreamLogger(cfg, self.names) if log_stream else None
        except Exception:
            self.close()
            raise
        self.disp = {l: 0.0 for l in self.dets.labels}
        self.paused = False
        self.inject_err = 0
        self.last = time.monotonic()
        self.fps = 0.0
        mode = "파라미터만" if not self.triggers_on else ("on/off + 파라미터" if self.pranges else "on/off")
        log(f"실행 시작 [{mode}]  입력: {SOURCE}" + ("  (VTS 연결 없이 테스트)" if dry_run else "")
            + ("  (방송 녹화 중)" if self.logger else ""))

    # ---- 명령
    def _handle(self, name, arg):
        act = arg if name == "hotkey" else name
        if act == "pause":
            self.paused = not self.paused
            log(f"{time.strftime('%H:%M:%S')}  {'⏸ 일시정지' if self.paused else '▶ 재개'}")
            if self.paused:
                self._release_all()
        elif act == "mark":
            if self.logger:
                self.logger.mark()
                log(f"{time.strftime('%H:%M:%S')}  ★ 표시")
        elif act == "release_all":
            self._release_all()
            if self.guard:
                self.guard.block_all()
            log(f"{time.strftime('%H:%M:%S')}  ■ 모두 끄기" + (f" ({self.cfg['manual']['hold_sec']}초 동안 자동 켜짐 멈춤)" if self.guard else ""))
        elif act == "toggle_triggers":
            if not self.engine.groups:
                log("[안내] on/off할 표정이 없어서 전환할 게 없어요.")
                return
            self.triggers_on = not self.triggers_on
            if not self.triggers_on:
                self._release_all()
            log(f"{time.strftime('%H:%M:%S')}  표정 on/off {'켬' if self.triggers_on else '끔 (파라미터만)'}")

    def _release_all(self):
        for ev in self.engine.release_all():
            if self.runner:
                self.runner.fire(*ev)

    # ---- 한 프레임
    def step(self):
        for name, arg in self._drain():
            self._handle(name, arg)
        img, feat = self.src.read()
        if img is None:
            return None
        now = time.monotonic()
        dt, self.last = min(max(now - self.last, 1e-3), 0.2), now
        self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)
        if self.logger:
            self.logger.log(img, feat)
        if feat is None:
            self.window.clear()
            raw, inputs = None, {}
        else:
            raw = predict_all(self.dets, self.window.push(feat))
            inputs = dict(zip(self.names, feat))
        a = self.cfg["detection"]["smoothing"]
        for l in self.disp:
            self.disp[l] = a * (raw or {}).get(l, 0.0) + (1 - a) * self.disp[l]

        blocked = {}
        if self.guard:
            self.guard.update(now)
            blocked = self.guard.blocked(now)
        if self.triggers_on and not self.paused:
            for ev in self.engine.update(raw, now, blocked=set(blocked)):
                self.runner.fire(*ev) if self.runner else None
        values = self.motions.update(raw, inputs, dt, active=not self.paused)
        if self.vts and values:
            try:
                self.vts.inject(values)
                self.inject_err = 0
            except Exception as e:
                self.inject_err += 1
                if self.inject_err in (1, 100):
                    log(f"[경고] VTS 파라미터 전송 실패: {e}")
        return {"image": img, "face": feat is not None, "probs": dict(self.disp),
                "trigger_probs": dict(self.engine.probs), "groups": {g: list(m) for g, m in self.engine.groups.items()},
                "active": self.engine.active_labels(), "blocked": blocked, "values": values,
                "pranges": self.pranges, "paused": self.paused, "triggers_on": self.triggers_on,
                "logging": self.logger is not None, "marks": self.logger.marks if self.logger else 0,
                "fps": self.fps, "on_threshold": self.cfg["detection"]["on_threshold"]}

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if getattr(self, "runner", None):
                for ev in self.engine.release_all():
                    self.runner.fire(*ev)
        except Exception:
            pass
        for x in (self.hk,):
            if x:
                x.stop()
        if self.logger:
            self.logger.close()
        if self.src:
            self.src.close()
        if self.vts:
            self.vts.close()


def check_vts(cfg):
    """VTS 연결·인증·모델·트래킹 상태를 한 번에 확인 (마법사용)."""
    vts = VTSClient(cfg["vts"], role="확인")
    try:
        vts.authenticate()
        info = {"model": "", "model_loaded": False}
        try:
            cm = vts.request("CurrentModelRequest")
            info.update(model=cm.get("modelName", ""), model_loaded=bool(cm.get("modelLoaded")))
        except Exception:
            pass
        info["expressions"] = vts.expressions()
        info["hotkeys"] = vts.hotkeys()
        try:
            d = vts.request("InputParameterListRequest")
            info["inputs"] = [p["name"] for p in d.get("defaultParameters", [])]
            custom = d.get("customParameters", [])
            info["custom_inputs"] = [(p["name"], p.get("addedBy", "")) for p in custom]
            info["vbridger_inputs"] = [p["name"] for p in select_custom_inputs(custom, cfg)]
            info["vbridger_found"] = any("vbridger" in str(p.get("addedBy", "")).lower() for p in custom)
        except Exception:
            info.update(inputs=[], custom_inputs=[], vbridger_inputs=[], vbridger_found=False)
        try:
            info["face_found"] = bool(vts.request("FaceFoundRequest").get("found"))
        except Exception:
            info["face_found"] = None
        return info
    finally:
        vts.close()


def list_vts(cfg):
    """VTS 모델의 핫키·표정 파일·입력값 목록."""
    vts = VTSClient(cfg["vts"], role="목록")
    try:
        vts.authenticate()
        hk = vts.hotkeys()
        ex = vts.expressions()
        try:
            d = vts.request("InputParameterListRequest")
            if SOURCE == "vbridger":
                inputs = [p["name"] for p in select_custom_inputs(d.get("customParameters", []), cfg)]
            else:
                inputs = [p["name"] for p in d.get("defaultParameters", [])]
        except Exception:
            inputs = []
    finally:
        vts.close()
    return hk, ex, inputs


# ----------------------------------------------------------------------------
# 후보 찾기: mine
# ----------------------------------------------------------------------------
def load_stream(sess_dir, names):
    """방송 녹화를 읽어 names 순서로 맞춰요 (없는 값은 0)."""
    import numpy as np
    with open(sess_dir / "frames.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    F = np.zeros((n, len(names)))
    face = np.zeros(n, bool)
    mark = np.zeros(n, bool)
    t = np.zeros(n)
    have = [k for k in names if rows and k in rows[0]]
    idx = [names.index(k) for k in have]
    for i, r in enumerate(rows):
        t[i] = float(r["t"])
        mark[i] = r["mark"] == "1"
        if r["face"] == "1":
            face[i] = True
            F[i, idx] = [float(r[k]) for k in have]
    return F, face, mark, t


def face_runs(face):
    runs, s = [], None
    for i, v in enumerate(face):
        if v and s is None:
            s = i
        elif not v and s is not None:
            runs.append((s, i)); s = None
    if s is not None:
        runs.append((s, len(face)))
    return runs


def stream_window_features(F, face, w):
    import numpy as np
    X = np.zeros((len(F), F.shape[1] * 2))
    for s, e in face_runs(face):
        X[s:e] = window_features(F[s:e], w)
    return X


def find_episodes(score, on, keep, min_len, max_gap):
    eps, s = [], None
    for i, v in enumerate(score):
        if s is None and v >= on:
            s = i
        elif s is not None and v < keep:
            eps.append([s, i]); s = None
    if s is not None:
        eps.append([s, len(score)])
    merged = []
    for s, e in eps:
        if merged and s - merged[-1][1] <= max_gap:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if e - s >= min_len]


def load_applied():
    if APPLIED_PATH.exists():
        return json.loads(APPLIED_PATH.read_text(encoding="utf-8"))
    return {"ids": [], "reviews": []}


def pick_thumbs(thumb_idx, s, peak, e):
    import bisect
    out = []
    for f in (s, peak, max(s, e - 1)):
        if not thumb_idx:
            out.append(""); continue
        j = bisect.bisect_left(thumb_idx, f)
        cands = [thumb_idx[k] for k in (j - 2, j - 1, j, j + 1) if 0 <= k < len(thumb_idx)]
        inside = [c for c in cands if s <= c < e]
        out.append(min(inside or cands, key=lambda x: abs(x - f)))
    return out


def select_candidates(eps, max_n):
    eps = sorted(eps, key=lambda e: -e["peak"])
    strong = [e for e in eps if e["peak"] >= 0.7]
    weak = [e for e in eps if e["peak"] < 0.7]
    n_weak = min(len(weak), max(max_n // 3, max_n - len(strong)))
    if n_weak and len(weak) > n_weak:
        step = len(weak) / n_weak
        weak = [weak[int(i * step)] for i in range(n_weak)]
    else:
        weak = weak[:n_weak]
    strong = strong[:max_n - len(weak)]
    marked = [e for e in eps if e["marked"] and e not in strong and e not in weak]
    return sorted(strong + weak + marked, key=lambda e: -e["peak"])


def mine(cfg, sessions=None, open_browser=True):
    """방송 녹화에서 후보·새 패턴을 찾아 검토 페이지를 만들어요. 반환: 페이지 경로."""
    import warnings
    import numpy as np
    from sklearn.cluster import HDBSCAN
    from sklearn.metrics import pairwise_distances
    from sklearn.neighbors import NearestNeighbors
    from sklearn.preprocessing import StandardScaler

    mc = cfg["mine"]
    bundle = load_model()
    dets, w, names = bundle["detectors"], bundle["window"], bundle["features"]
    all_sess = sorted(p for p in STREAMS_DIR.glob("*") if (p / "frames.csv").exists()) if STREAMS_DIR.exists() else []
    if sessions:
        all_sess = [p for p in all_sess if p.name in sessions]
    if not all_sess:
        raise AppError("방송 녹화가 없어요. 먼저 [방송 녹화]나 [실행 + 방송 녹화]로 녹화하세요.")
    applied = set(load_applied()["ids"])

    rng = random.Random(0)
    segs, _ = load_segments()
    tr = [(l, F[:int(len(F) * 0.8)]) for l, F in segs if len(F) >= 10]
    te = [(l, F[int(len(F) * 0.8):]) for l, F in segs if len(F) >= 10]
    Xk, _, _ = build_dataset(segs, cfg, w, False, rng, names)
    Xtr, _, _ = build_dataset(tr, cfg, w, False, rng, names)
    Xte, _, _ = build_dataset(te, cfg, w, False, rng, names)
    scaler = StandardScaler().fit(Xk)
    sub = lambda A, n: A[np.random.default_rng(0).choice(len(A), n, replace=False)] if len(A) > n else A
    nn_tr = NearestNeighbors(n_neighbors=1).fit(sub(scaler.transform(Xtr), 6000))
    held_d = nn_tr.kneighbors(sub(scaler.transform(Xte), 3000), 1)[0][:, 0]
    novelty_th = float(np.percentile(held_d, mc["novelty_percentile"])) * float(mc["novelty_scale"])
    nn = NearestNeighbors(n_neighbors=1).fit(sub(scaler.transform(Xk), 6000))

    label_eps = {l: [] for l in dets.labels}
    novel_eps = []
    total_sec = 0.0
    for sess in all_sess:
        F, face, mark, t = load_stream(sess, names)
        if not face.any():
            continue
        total_sec += t[-1] if len(t) else 0
        thumb_idx = sorted(int(p.stem) for p in (sess / "thumbs").glob("*.jpg"))
        rel = lambda i: f"../streams/{sess.name}/thumbs/{i}.jpg" if i != "" else ""
        X = stream_window_features(F, face, w)
        P = np.zeros((len(F), len(dets.labels)))
        P[face] = dets.proba(X[face])

        def make_ep(s, e, label, peak_i, peak, raw=False):
            # 시간 창은 실제보다 약 w/2 늦게 켜지고 꺼져요 → 실제 표정이 있던 프레임으로 당겨요
            if not raw:
                sh = w // 2
                s, e, peak_i = max(0, s - sh), max(1, e - sh), max(0, peak_i - sh)
                e = max(e, s + 1)
            return {"id": f"{sess.name}:{s}-{e}:{label}", "session": sess.name, "start": int(s), "end": int(e),
                    "label": label, "peak": round(float(peak), 3), "t0": float(t[s]), "t1": float(t[e - 1]),
                    "marked": bool(mark[s:e].any()),
                    "thumbs": [rel(i) for i in pick_thumbs(thumb_idx, s, peak_i, e)], "_X": np.median(X[s:e], 0)}

        for j, lab in enumerate(dets.labels):
            for s, e in find_episodes(P[:, j], mc["episode_on"], mc["episode_keep"], mc["min_frames"], mc["max_gap"]):
                pk = s + int(P[s:e, j].argmax())
                ep = make_ep(s, e, lab, pk, P[pk, j])
                if ep["id"] not in applied:
                    label_eps[lab].append(ep)

        idx = np.where(face)[0][::3]
        d = np.zeros(len(F))
        if len(idx):
            dd = nn.kneighbors(scaler.transform(X[idx]), 1)[0][:, 0]
            for k, i in enumerate(idx):
                d[i:i + 3] = dd[k]
        near_known = np.zeros(len(F), bool)
        for i in np.where(P.max(1) >= mc["episode_on"])[0]:
            near_known[max(0, i - w):i + w + 1] = True
        novel = (face & (d > novelty_th) & ~near_known).astype(float)
        spans = find_episodes(novel, 0.5, 0.5, mc["novel_min_frames"], mc["max_gap"])
        covered = np.zeros(len(F), bool)
        for s, e in spans:
            covered[s:e] = True
        for lab in label_eps:
            for ep in label_eps[lab]:
                if ep["session"] == sess.name:
                    covered[ep["start"]:ep["end"]] = True
        mark_peak = {}
        for m in np.where(mark & ~covered)[0]:
            s, e = max(0, m - 15), min(len(F), m + 45)
            if face[s:e].sum() >= mc["min_frames"]:
                spans.append((s, e)); covered[s:e] = True
                mark_peak[(s, e)] = int(m)
        for s, e in spans:
            pk = mark_peak.get((s, e), s + int(d[s:e].argmax()))
            ep = make_ep(s, e, "novel", pk, 0, raw=(s, e) in mark_peak)
            if ep["id"] not in applied:
                novel_eps.append(ep)

    clusters = []
    if len(novel_eps) >= mc["min_cluster_size"]:
        Z = scaler.transform(np.array([e["_X"] for e in novel_eps]))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            lab = HDBSCAN(min_cluster_size=int(mc["min_cluster_size"]), min_samples=2,
                          allow_single_cluster=True).fit_predict(Z)
        D = pairwise_distances(Z)
        reach = {}
        for c in set(lab) - {-1}:
            m = np.where(lab == c)[0]
            reach[c] = (D[np.ix_(m, m)] + np.eye(len(m)) * 1e9).min(1).max() * 1.25
        for i in np.where(lab == -1)[0]:
            best = None
            for c, r in reach.items():
                dmin = D[i, lab == c].min()
                if dmin <= r and (best is None or dmin < best[1]):
                    best = (c, dmin)
            if best:
                lab[i] = best[0]
        for c in sorted(set(lab) - {-1}, key=lambda c: -(lab == c).sum()):
            eps = [e for e, l in zip(novel_eps, lab) if l == c]
            clusters.append({"episodes": eps, "marked": sum(e["marked"] for e in eps)})
        lone_marked = [e for e, l in zip(novel_eps, lab) if l == -1 and e["marked"]]
    else:
        lone_marked = [e for e in novel_eps if e["marked"]]
    for e in lone_marked:
        clusters.append({"episodes": [e], "marked": 1})
    clusters = clusters[:int(mc["max_clusters"])]
    for i, c in enumerate(clusters):
        c["id"] = i

    sections = [{"label": l, "items": select_candidates(label_eps[l], int(mc["max_per_label"]))} for l in dets.labels]
    for sec in sections:
        for e in sec["items"]:
            e.pop("_X", None)
    for c in clusters:
        for e in c["episodes"]:
            e.pop("_X", None)

    all_labels = []
    for l in [x["name"] for x in cfg["labels"]] + dets.labels:
        if l not in all_labels and l != "other":
            all_labels.append(l)
    review_id = time.strftime("%Y%m%d_%H%M%S")
    data = {"review_id": review_id, "sessions": [s.name for s in all_sess], "minutes": round(total_sec / 60, 1),
            "label_sections": sections, "clusters": clusters, "all_labels": all_labels}
    MINE_DIR.mkdir(parents=True, exist_ok=True)
    out = MINE_DIR / f"review_{review_id}.html"
    html = TEMPLATE_PATH.read_text(encoding="utf-8").replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out.write_text(html, encoding="utf-8")

    log(f"방송 {len(all_sess)}개, {total_sec / 60:.1f}분 분석")
    for sec in sections:
        log(f"  {sec['label']:>16}: 후보 {len(label_eps[sec['label']])}개 중 {len(sec['items'])}개 표시")
    log(f"  {'새 패턴':>14}: 이상 구간 {len(novel_eps)}개 → 패턴 {len(clusters)}개")
    log(f"\n검토 페이지 → {out}")
    log("브라우저에서 ✓/✗를 고르고 [결과 저장]을 누른 뒤, 저장된 review.json을 [검토 결과 반영]으로 넣으세요.")
    if open_browser:
        try:
            import webbrowser
            webbrowser.open(out.resolve().as_uri())
        except Exception:
            pass
    return out


def next_free_key(cfg):
    used = {str(l["key"]) for l in cfg["labels"]}
    for k in "0123456789abcdefghijklnortuvwxyz":  # m, p, q, s 는 다른 기능에서 쓰므로 제외
        if k not in used:
            return k
    return None


def apply_review(cfg, path):
    path = Path(path)
    if not path.exists():
        raise AppError(f"파일이 없어요: {path}")
    review = json.loads(path.read_text(encoding="utf-8"))
    applied = load_applied()
    done = set(applied["ids"])
    migrate_old_csv()
    SRC_DIR.mkdir(parents=True, exist_ok=True)
    names = samples_header_names()
    if names is None:
        raise AppError("학습 데이터(samples.csv)가 없어요. 먼저 표정 녹화를 하세요.")
    next_seg = 1
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            next_seg = max(next_seg, int(row["segment"]) + 1)
    cache, counts, skipped = {}, {}, 0
    with open(DATA_PATH, "a", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        for d in review["decisions"]:
            if d["id"] in done:
                skipped += 1
                continue
            sess = STREAMS_DIR / d["session"]
            if not (sess / "frames.csv").exists():
                log(f"[경고] 방송 녹화를 찾을 수 없어 건너뜀: {d['session']}")
                continue
            if d["session"] not in cache:
                cache[d["session"]] = load_stream(sess, names)
            F, face, _, _ = cache[d["session"]]
            n = 0
            for i in range(d["start"], min(d["end"], len(F))):
                if face[i]:
                    wr.writerow([d["label"], next_seg] + [f"{v:.5f}" for v in F[i]])
                    n += 1
            next_seg += 1
            counts[d["label"]] = counts.get(d["label"], 0) + n
            done.add(d["id"])

    known = {l["name"] for l in cfg["labels"]}
    added = []
    for lab in counts:
        if lab not in known and lab != "other":
            k = next_free_key(cfg)
            cfg["labels"].append({"key": k, "name": lab, "group": "face"})
            added.append((lab, k))
    if added:
        save_config(cfg)
    applied["ids"] = sorted(done)
    applied["reviews"].append({"file": str(path), "review": review.get("review"),
                               "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    MINE_DIR.mkdir(parents=True, exist_ok=True)
    APPLIED_PATH.write_text(json.dumps(applied, ensure_ascii=False), encoding="utf-8")
    log("학습 데이터에 추가된 프레임 수:")
    for lab, n in sorted(counts.items()):
        log(f"  {lab:>16}: +{n}" + (" (반례: 아무 표정도 아님)" if lab == "other" else ""))
    if skipped:
        log(f"  (이미 반영된 {skipped}개는 건너뜀)")
    for lab, k in added:
        log(f"[안내] 새 레이블 '{lab}'을 설정에 추가했어요 (key {k}). 켤 표정/핫키(action)를 지정해야 발동돼요.")
    log("이제 [학습]을 다시 하세요.")
    return counts, added
