"""config.json 기본값·읽기·저장."""
import json

from . import paths
from .logs import AppError, log
from .paths import migrate_layout, use_source


DEFAULT_CONFIG = {
    "camera": 0,
    "input": {"source": "vts", "vts_fps": 30,
              "vts_exclude_prefixes": ["Mouse", "Hand", "FacePosition"],
              # VBridger: 웃음·눈·고개는 VTS 기본 입력으로, 나머지는 '커스텀 입력'으로 들어와요. 둘 다 읽어요
              "vbridger_added_by": "auto",      # 커스텀 입력 중 읽을 것. auto = 'VBridger'가 만든 값 우선, 없으면 다른 플러그인 값 전부
              "vbridger_normalize": True,       # 커스텀 값마다 다른 범위(Min~Max)를 0~1로 맞춰요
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
    # 시간은 모두 초 단위예요 (입력이 30fps보다 느려도 똑같이 동작하게). 표정마다 따로 정한 값이 있으면 그걸 써요.
    "detection": {"on_threshold": 0.75, "off_threshold": 0.45, "hold_sec": 0.2,
                  "min_active_sec": 0.8, "smoothing_sec": 0.05, "window_sec": 0.5, "cooldown_sec": 0.0},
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
    "mine": {"episode_on": 0.3, "episode_keep": 0.15, "min_sec": 0.27, "max_gap_sec": 0.33,
             "max_episode_sec": 8.0,           # 이보다 긴 구간: 표정 후보는 잘라서, 새 패턴은 자세 변화로 보고 빼요
             "max_per_label": 40, "novel_min_sec": 0.5, "novelty_percentile": 99, "novelty_scale": 1.0,
             "novelty_block_sec": 2.0,         # 새로움 기준을 잴 때 녹화를 이 길이 구간으로 떼어 둬요
             "loss_pad_sec": 1.0,              # 얼굴을 놓친 앞뒤로 버리는 시간
             "still_sec": 0.3,                 # 값이 이 시간 넘게 똑같으면 '놓침'으로 봐요
             "common_ratio": 0.02, "common_min_sec": 30,   # 방송에서 이만큼 자주 보인 얼굴은 '평소 얼굴'
             "head_pose_limit": 3.0, "head_motion_limit": 1.0,   # 머리가 평소보다 크게 돌아가거나 움직인 구간은 빼요
             "per_hour_cap": 6,                # 패턴 순서를 정할 때 방송 1시간에 셀 최대 횟수
             "min_cluster_size": 3, "max_clusters": 12},
}
SECTIONS = ("input", "vts", "detection", "train", "manual", "hotkeys", "stream", "mine", "obs", "ui")
TRIGGER_KEYS = ("on_threshold", "off_threshold", "cooldown_sec")   # 표정마다 따로 정할 수 있는 값
OLD_FPS = 30.0   # 0.9.7 이전 프레임 단위 값은 30fps 기준이었어요


def _migrate_units(cfg):
    """0.9.7 이전 프레임 단위 값을 초 단위로 바꿔요."""
    import math
    d = cfg.get("detection")
    if isinstance(d, dict):
        if "hold_frames" in d:
            d.setdefault("hold_sec", round(float(d["hold_frames"]) / OLD_FPS, 3))
            d.pop("hold_frames")
        if "window_frames" in d:
            d.setdefault("window_sec", round(float(d["window_frames"]) / OLD_FPS, 3))
            d.pop("window_frames")
        if "smoothing" in d:      # 프레임마다 섞는 비율(1=없음) → 시간 상수(초)
            a = float(d.pop("smoothing"))
            tau = 0.0 if a >= 1 else (10.0 if a <= 0 else (1 / OLD_FPS) / -math.log(1 - a))
            d.setdefault("smoothing_sec", round(tau, 3))
    m = cfg.get("mine")
    if isinstance(m, dict):
        for old, new in (("min_frames", "min_sec"), ("max_gap", "max_gap_sec"), ("novel_min_frames", "novel_min_sec")):
            if old in m:
                m.setdefault(new, round(float(m.pop(old)) / OLD_FPS, 3))


def is_trigger(label):
    return bool(label.get("action"))


def apply_common_triggers(cfg, old):
    """공통값을 바꾸면, 예전 공통값을 그대로 쓰던 표정도 새 값으로 바꿔요 (따로 정한 값은 그대로).
    반환: 꺼짐 기준이 켜짐 기준 이상이 되는 표정 이름 (없으면 None)."""
    d = cfg["detection"]
    for l in cfg["labels"]:
        if not is_trigger(l):
            continue
        for k in TRIGGER_KEYS:
            if abs(float(l.get(k, old[k])) - float(old[k])) < 1e-6:
                l[k] = d[k]
        if float(l.get("off_threshold", d["off_threshold"])) >= float(l.get("on_threshold", d["on_threshold"])):
            return l["name"]
    return None


def trigger_settings(cfg):
    """{표정 이름: {on_threshold, off_threshold, cooldown_sec}} (따로 안 정한 값은 공통값)"""
    d = cfg["detection"]
    return {l["name"]: {k: float(l.get(k, d[k])) for k in TRIGGER_KEYS} for l in cfg["labels"]}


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
    _migrate_units(cfg)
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
    d = cfg["detection"]
    for l in cfg["labels"]:
        l.setdefault("group", "face")
        if is_trigger(l):   # 0.9.7 이전 config: 표정마다 공통값을 그대로 옮겨 둬요
            for k in TRIGGER_KEYS:
                l.setdefault(k, d[k])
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
