import sys, json, math, random, shutil, time, csv, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import vts_core as core

def setup_app(tmp, cfg):
    tmp = Path(tmp); shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    core.CONFIG_PATH = tmp / "config.json"; core.DATA_ROOT = tmp / "data"
    core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"; core.FACE_MODEL_PATH = core.DATA_ROOT / "face_landmarker.task"
    core.DATA_ROOT.mkdir(parents=True)
    core.CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    return tmp

N = core.BLENDSHAPE_NAMES; IX = {n: i for i, n in enumerate(N)}
rng = np.random.default_rng(5); R = random.Random(5)

def bs_frame(state, t, k=1.0):
    v = rng.random(len(N)) * 0.08
    if "talk" in state:
        o = abs(math.sin(t * 9 + R.random()))
        v[IX["jawOpen"]] = .1 + .5 * o; v[IX["mouthClose"]] = .3 * (1 - o); v[IX["mouthFunnel"]] = .2 * R.random()
        v[IX["mouthLowerDownLeft"]] = v[IX["mouthLowerDownRight"]] = .4 * o
    if "smile" in state:
        v[IX["mouthSmileLeft"]] = v[IX["mouthSmileRight"]] = .75 * k
        v[IX["cheekSquintLeft"]] = v[IX["cheekSquintRight"]] = .6 * k; v[IX["eyeSquintLeft"]] = v[IX["eyeSquintRight"]] = .5 * k
    if "xd" in state:
        v[IX["eyeBlinkLeft"]] = v[IX["eyeBlinkRight"]] = .95; v[IX["jawOpen"]] = .75
        v[IX["mouthSmileLeft"]] = v[IX["mouthSmileRight"]] = .5; v[IX["browInnerUp"]] = .5
    if "pout" in state: v[IX["mouthPucker"]] = .85
    if "sad" in state: v[IX["browInnerUp"]] = .8; v[IX["mouthFrownLeft"]] = v[IX["mouthFrownRight"]] = .6
    return np.clip(v + rng.normal(0, .04, len(N)), 0, 1)

VTS_NAMES = ["FaceAngleX", "FaceAngleY", "FaceAngleZ", "MouthSmile", "MouthOpen", "Brows", "BrowLeftY", "BrowRightY",
             "EyeOpenLeft", "EyeOpenRight", "EyeLeftX", "EyeLeftY", "EyeRightX", "EyeRightY", "CheekPuff", "TongueOut",
             "MouthX", "VoiceVolume", "FacePositionX", "FacePositionY", "FacePositionZ", "MousePositionX", "MousePositionY"]

def vts_frame(state, t):
    v = {n: float(rng.normal(0, .03)) for n in VTS_NAMES}
    v.update(MouthSmile=.5 + rng.normal(0, .04), Brows=.5 + rng.normal(0, .04), BrowLeftY=.5, BrowRightY=.5,
             EyeOpenLeft=.9 + rng.normal(0, .04), EyeOpenRight=.9 + rng.normal(0, .04))
    v["FaceAngleX"] = 3 * math.sin(t * .7); v["FacePositionX"] = 5 * math.sin(t * .3); v["MousePositionX"] = R.random()
    if "talk" in state:
        o = abs(math.sin(t * 9 + R.random())); v["MouthOpen"] = .1 + .6 * o; v["VoiceVolume"] = .3 + .5 * o
    if "smile" in state: v["MouthSmile"] = .95; v["EyeOpenLeft"] = v["EyeOpenRight"] = .55
    if "xd" in state: v["EyeOpenLeft"] = v["EyeOpenRight"] = .02; v["MouthOpen"] = .8; v["MouthSmile"] = .8
    if "tilt" in state: v["FaceAngleZ"] = 18 + rng.normal(0, 1.5)       # 고개 갸웃 (웹캠 블렌드셰이프로는 불가능했던 것)
    if "sad" in state: v["MouthSmile"] = .1; v["Brows"] = .15; v["BrowLeftY"] = v["BrowRightY"] = .2
    if "puff" in state: v["CheekPuff"] = .9
    return v

class FakeSource:
    """스케줄대로 값을 내보내는 가짜 입력 (실시간 30fps)."""
    def __init__(self, schedule, maker, names, realtime=True):
        self.seq = [st for st, sec in schedule for _ in range(int(sec * 30))]
        self.maker, self.names, self.i, self.realtime = maker, list(names), 0, realtime
        self.t0 = time.monotonic(); self.state = None
    def read(self):
        if self.i >= len(self.seq): return None, None
        if self.realtime:
            target = self.t0 + self.i / 30
            d = target - time.monotonic()
            if d > 0: time.sleep(d)
        st = self.seq[self.i]; self.state = st; self.i += 1
        img = np.zeros((240, 320, 3), np.uint8)
        if st == "noface": return img, None
        v = self.maker(st, self.i / 30)
        if isinstance(v, dict): return img, [v.get(n, 0.0) for n in self.names]
        return img, list(v)
    def close(self): pass

def write_samples(path, plan, maker, names, old_v1=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow((["label"] if old_v1 else ["label", "segment"]) + list(names)); seg = 0
        for lab, st, n in plan:
            seg += 1
            for i in range(n):
                v = maker(st, i / 30); v = [v.get(k, 0.0) for k in names] if isinstance(v, dict) else list(v)
                w.writerow(([lab] if old_v1 else [lab, seg]) + [f"{x:.5f}" for x in v])
