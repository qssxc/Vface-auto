"""입력값 이름(웹캠 블렌드셰이프·VTS 기본 입력), 말할 때 쓰는 값, 0.5초 시간 창 특징."""
from collections import deque

from . import paths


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

SPEECH_KEYWORDS = ("jaw", "mouthopen", "voice", "funnel", "pucker", "lowerdown", "upperup",
                   "mouthroll", "shrug", "mouthpress", "mouthclose", "mouthx")


def speech_indices(names):
    """말할 때 움직이는 값의 위치. VBridger 출력은 이름이 사용자마다 달라서 키워드로 찾아요."""
    if paths.SOURCE == "vbridger":
        return [i for i, n in enumerate(names)
                if n in SPEECH_NAMES or any(k in n.lower() for k in SPEECH_KEYWORDS)]
    return [i for i, n in enumerate(names) if n in SPEECH_NAMES]


# 머리 방향·위치 값: 표정이 아니라서 방송 후보 찾기의 '새로움' 특징에서는 빼고, 크게 움직인 구간을 거르는 데만 써요
HEAD_KEYWORDS = ("faceangle", "faceposition", "facepos", "headrot", "headpos", "headangle",
                 "headyaw", "headpitch", "headroll", "bodyrot", "bodypos", "bodyangle")


def head_indices(names):
    out = []
    for i, n in enumerate(names):
        low = n.lower()
        if any(k in low for k in HEAD_KEYWORDS) or low.startswith(("head", "body")):
            out.append(i)
    return out


# ----------------------------------------------------------------------------
# 시간 창 특징: 최근 0.5초(window_sec)의 평균 + 표준편차
# ----------------------------------------------------------------------------
WIN_EPS = 1e-3   # 창 경계에 걸친 프레임 (예: 0.5초 전 프레임)은 넣지 않아요 → 30fps에서 15프레임


def nominal_fps(cfg):
    """녹화(samples.csv)에는 시각이 없어서, 녹화할 때의 입력 속도로 창 길이를 프레임으로 바꿔요."""
    if paths.SOURCE in ("vts", "vbridger"):
        return max(1.0, min(float(cfg["input"].get("vts_fps", 30)), 50.0))
    return 30.0


def window_frames(win_sec, fps):
    return max(1, int(round(float(win_sec) * float(fps))))


def window_features(frames, w, t=None):
    """frames: (n, k) → (n, 2k). 각 프레임은 '자기 포함 직전 창'으로 계산.
    t(초)를 주면 w는 창 길이(초)예요 → 실제 수신 속도와 상관없이 같은 시간 창. 없으면 w는 프레임 수."""
    import numpy as np
    F = np.asarray(frames, dtype=float)
    n = len(F)
    if n == 0:
        return np.zeros((0, F.shape[1] * 2 if F.ndim == 2 else 0))
    c1 = np.vstack([np.zeros((1, F.shape[1])), np.cumsum(F, 0)])
    c2 = np.vstack([np.zeros((1, F.shape[1])), np.cumsum(F * F, 0)])
    end = np.arange(1, n + 1)
    if t is None:
        start = np.maximum(0, end - int(w))
    else:
        t = np.asarray(t, dtype=float)
        start = np.minimum(np.searchsorted(t, t - float(w) + WIN_EPS, side="left"), end - 1)
    cnt = (end - start)[:, None]
    mean = (c1[end] - c1[start]) / cnt
    var = np.maximum((c2[end] - c2[start]) / cnt - mean ** 2, 0)
    return np.hstack([mean, np.sqrt(var)])


def smoothing_alpha(tau, dt):
    """시간 상수 tau(초)의 지수 평활에서 dt초 동안 새 값을 섞는 비율. tau=0이면 평활 없음."""
    import math
    if tau <= 0:
        return 1.0
    return 1.0 - math.exp(-max(dt, 0.0) / tau)


class OnlineWindow:
    """실시간용 시간 창. 최근 win_sec초 안에 들어온 프레임만 써요 (수신 속도가 떨어져도 같은 시간 창)."""

    def __init__(self, win_sec, max_frames=600):
        self.win = float(win_sec)
        self.buf = deque(maxlen=max_frames)

    def push(self, feat, now=None):
        import time
        import numpy as np
        now = time.monotonic() if now is None else now
        self.buf.append((now, feat))
        while self.buf and self.buf[0][0] <= now - self.win + WIN_EPS:
            self.buf.popleft()
        F = np.array([f for _, f in self.buf], dtype=float)
        return np.concatenate([F.mean(0), F.std(0)])

    def clear(self):
        self.buf.clear()
