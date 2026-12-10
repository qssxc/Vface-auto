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
