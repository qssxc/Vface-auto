"""파라미터 연속 제어(꼬리 흔들기·귀): 입력 확인, 웹캠 전용 값 변환, 모션 엔진."""
import math
import random
import re

from . import paths
from .features import BLENDSHAPE_NAMES
from .logs import AppError, log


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
                    warns.append(f"{name}: 입력값 '{d[3:]}'이 지금 입력({paths.SOURCE})에 없어요 → 0으로 처리")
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


# VBridger 기본 출력은 Min~Max로 0~1 정규화돼서 들어와요. 범위가 VTS와 다른 것만 따로 적어요.
#   EyeOpen = 1 − eyeBlink + eyeWide/2 (0~1.5) → ÷1.5,  MouthX (−1~1) → (x+1)/2
BS_TO_VBRIDGER = {
    "eyeWideLeft": (2 / 3, 1 / 3), "eyeWideRight": (2 / 3, 1 / 3),
    "eyeBlinkLeft": (2 / 3, -2 / 3), "eyeBlinkRight": (2 / 3, -2 / 3),
    "eyeSquintLeft": (2 / 3, -1 / 3), "eyeSquintRight": (2 / 3, -1 / 3),
    "mouthLeft": (0.5, -0.5), "mouthRight": (0.5, 0.5),
}


def adapt_motions(motions, source=None, names=None):
    """웹캠이 아닌 입력에서 웹캠 전용 값(bs:이름)을 쓰는 움직임을 그 입력의 값(in:이름)으로 바꿔요.
    VBridger: 같은 이름(대소문자 무시)의 출력이 있으면 그대로, 없으면 VTS 이름으로.
    반환: (바뀐 motions, 안내 문구 목록). 원본은 건드리지 않아요."""
    import copy as _copy
    source = source or paths.SOURCE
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
                f = BS_TO_VBRIDGER.get(bs, (base, k)) if source == "vbridger" else (base, k)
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
