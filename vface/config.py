"""config.json 기본값·읽기·저장."""
import json

from . import paths
from .logs import AppError, log
from .paths import migrate_layout, use_source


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
    "ui": {"theme": "system",          # 화면 테마: system(윈도우 설정 따르기) / light / dark
           "mini_window": False,         # 실행할 때 작은 창(항상 위) 띄우기 — 방송 캡처와 꼬일 수 있어서 기본 꺼짐
           "tray": False},               # 알림 영역(트레이) 아이콘 — 기본 꺼짐
    "stream": {"thumb_fps": 5, "thumb_width": 160},
    # OBS 화면: 미리보기·방송 녹화 썸네일만 OBS 소스의 스크린샷으로 (학습 값은 그대로). 비밀번호는 data/obs_password.txt
    "obs": {"enabled": False, "host": "localhost", "port": 4455, "source": "",
            "fps": 2, "width": 320, "use_in_run": False},
    "mine": {"episode_on": 0.3, "episode_keep": 0.15, "min_frames": 8, "max_gap": 10,
             "max_per_label": 40, "novel_min_frames": 15, "novelty_percentile": 99, "novelty_scale": 1.0,
             "min_cluster_size": 3, "max_clusters": 12},
}
SECTIONS = ("input", "vts", "detection", "train", "manual", "hotkeys", "stream", "mine", "obs", "ui")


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


# 레이블 키: 명령줄 녹화에서 누르는 키. m·p·q·s는 다른 기능에서 써서 빼요.
KEY_CHARS = "0123456789abcdefghijklnortuvwxyz"


def free_key(used):
    """아직 안 쓴 레이블 키. 한 글자 키를 다 쓰면 k1, k2 …를 줘요 (명령줄 녹화 키로는 못 쓰지만 겹치지 않아요)."""
    used = {str(k) for k in used}
    for k in KEY_CHARS:
        if k not in used:
            return k
    i = 1
    while f"k{i}" in used:
        i += 1
    return f"k{i}"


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
    paths.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    if not paths.CONFIG_PATH.exists():
        paths.CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False), encoding="utf-8")
        log(f"[안내] 기본 config.json을 만들었어요: {paths.CONFIG_PATH}")
    try:
        cfg = json.loads(paths.CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise AppError(f"config.json 형식 오류 ({e.lineno}번째 줄): {e.msg}")
    fill_defaults(cfg)
    migrate_layout()
    use_source(cfg["input"]["source"])
    return cfg


def save_config(cfg):
    clean = json.loads(json.dumps(cfg))
    paths.CONFIG_PATH.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
