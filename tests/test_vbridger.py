"""VBridger 입력: VTS 커스텀 입력 읽기 · 범위 정규화 · 자기 파라미터 제외 · 값 움직임으로 얼굴 판단
· 출력 이름이 바뀌면 안내 · 녹화 → 학습 → 실행 · 문제 보고 정보"""
import json, math, threading, time
from helpers import *
from mock_vts import MockVTS

# VBridger 기본 설정이 만드는 것과 비슷한 출력 (이름, 최소, 최대)
VB = [("FaceAngleX", -30, 30), ("FaceAngleY", -30, 30), ("FaceAngleZ", -30, 30),
      ("EyeOpenLeft", 0, 1.5), ("EyeOpenRight", 0, 1.5), ("MouthSmile", -1, 1), ("MouthOpen", 0, 1),
      ("JawOpen", 0, 1), ("MouthPuckerWiden", -1, 1), ("BrowInnerUp", 0, 1), ("BrowLeftY", -1, 1),
      ("BrowRightY", -1, 1), ("CheekPuffC", 0, 1), ("MouthPressLipOpen", -1, 1)]
VB_RANGE = {n: (lo, hi) for n, lo, hi in VB}


def vb_raw(state, t):
    v = {"FaceAngleX": 6 * math.sin(t * .7), "FaceAngleY": 3 * math.sin(t * .4), "FaceAngleZ": rng.normal(0, 1),
         "EyeOpenLeft": 1 + rng.normal(0, .04), "EyeOpenRight": 1 + rng.normal(0, .04),
         "MouthSmile": .1 + rng.normal(0, .05), "MouthOpen": abs(rng.normal(0, .02)), "JawOpen": abs(rng.normal(0, .02)),
         "MouthPuckerWiden": rng.normal(0, .05), "BrowInnerUp": abs(rng.normal(0, .03)), "BrowLeftY": rng.normal(0, .05),
         "BrowRightY": rng.normal(0, .05), "CheekPuffC": abs(rng.normal(0, .02)), "MouthPressLipOpen": rng.normal(0, .05)}
    if "talk" in state:
        o = abs(math.sin(t * 9 + R.random()))
        v["MouthOpen"] = .1 + .7 * o; v["JawOpen"] = .1 + .6 * o; v["MouthPressLipOpen"] = .6 * o - .2
    if "smile" in state:
        v["MouthSmile"] = .9; v["EyeOpenLeft"] = v["EyeOpenRight"] = .55
    if "xd" in state:
        v["EyeOpenLeft"] = v["EyeOpenRight"] = .03; v["MouthOpen"] = .8; v["MouthSmile"] = .7
    if "pout" in state:
        v["MouthPuckerWiden"] = -.85
    if "sad" in state:
        v["MouthSmile"] = -.7; v["BrowInnerUp"] = .8; v["BrowLeftY"] = v["BrowRightY"] = -.6
    return {k: min(max(x, VB_RANGE[k][0]), VB_RANGE[k][1]) for k, x in v.items()}


cfg = json.load(open(str(Path(__file__).resolve().parents[1] / "config.json")))
cfg["input"] = {"source": "vbridger", "vts_fps": 50}
cfg["motions"][2]["driven_by"] = "in:CheekPuffC"
cfg["manual"] = {"enabled": False}
cfg["hotkeys"] = {"enabled": False}
# 합성 데이터라 확률이 0.7~0.8에 걸쳐서 기준 0.75면 가끔 안 켜져요. 여기서는 흐름만 확인하므로 기준을 낮춰요.
cfg["detection"]["on_threshold"] = 0.65
setup_app("/tmp/app_vbridger", cfg)
cfg = core.load_config()
assert core.SOURCE == "vbridger" and core.SRC_DIR.name == "vbridger"

vts = MockVTS(port=8001)
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False}
vts.face_found = False                        # VTS 자체 트래킹은 꺼져 있음 (아이폰은 VBridger에 연결)
STATE = {"s": "n", "frozen": None, "vb": True, "hr": True}
vts.inputs = lambda: {"MouthSmile": 0.0, "MouthOpen": 0.0, "FaceAngleX": 0.0}   # 기본 입력은 멈춰 있음


def custom():
    out = [{"name": "HeartRate", "addedBy": "vts-heartrate", "value": 72, "min": 0, "max": 200}] if STATE["hr"] else []
    if not STATE["vb"]:
        return out
    raw = STATE["frozen"] or vb_raw(STATE["s"], time.monotonic())
    out += [{"name": n, "addedBy": "VBridger", "value": raw[n], "min": lo, "max": hi} for n, lo, hi in VB]
    return out


vts.custom = custom

# 1) 마법사 확인: VBridger 감지, 다른 플러그인·자기 파라미터 제외
info = core.check_vts(cfg)
print("VBridger 감지:", info["vbridger_found"], "출력", len(info["vbridger_inputs"]))
assert info["vbridger_found"] and sorted(info["vbridger_inputs"]) == sorted(n for n, _, _ in VB)
assert "HeartRate" not in info["vbridger_inputs"]
hk, ex, inputs = core.list_vts(cfg)
assert sorted(inputs) == sorted(n for n, _, _ in VB)

# 2) 소스: 정규화 범위, 얼굴 판단
src = core.open_source(cfg)
assert isinstance(src, core.VBridgerSource) and len(src.names) == len(VB)
vals = []
for _ in range(20):
    img, f = src.read()
    assert f is not None, "VTS가 '얼굴 없음'이어도 값이 움직이면 얼굴 있음"
    vals.append(f)
vals = np.array(vals)
assert vals.min() >= 0 and vals.max() <= 1, "모두 0~1로 정규화"
ix = {n: i for i, n in enumerate(src.names)}
assert abs(vals[:, ix["EyeOpenLeft"]].mean() - 1 / 1.5) < .05       # 1.0 / (0~1.5) → 0.67
assert abs(vals[:, ix["MouthSmile"]].mean() - .55) < .05            # 0.1 / (-1~1) → 0.55
sp = [src.names[i] for i in core.speech_indices(src.names)]
print("말할 때 쓰는 값:", sp)
assert {"MouthOpen", "JawOpen"} <= set(sp) and "MouthSmile" not in sp and "EyeOpenLeft" not in sp

STATE["frozen"] = vb_raw("n", 0)                                    # Start Sending을 끈 것처럼 값이 멈춤
core._recent.clear()
t0 = time.monotonic(); gone = None
while time.monotonic() - t0 < 2.0:
    img, f = src.read()
    if f is None and gone is None:
        gone = time.monotonic() - t0
print(f"값이 멈춘 뒤 '얼굴 없음'까지 {gone:.2f}초")
assert gone is not None and 0.8 < gone < 1.4
warn = [l for l in core.recent_log(50) if "그대로예요" in l]
assert len(warn) == 1, warn
STATE["frozen"] = None
for _ in range(3):
    img, f = src.read()
assert f is not None, "값이 다시 움직이면 얼굴 있음"
src.close()

# 3) VBridger가 없을 때 / 출력 이름이 바뀌었을 때
STATE["vb"] = False
core._recent.clear()
s2 = core.open_source(cfg)                     # VBridger가 없으면 다른 플러그인 값 + 경고
assert s2.names == ["HeartRate"] and any("못 찾아서" in l for l in core.recent_log(20)); s2.close()
STATE["hr"] = False
try:
    core.open_source(cfg); raise SystemExit("커스텀 입력이 하나도 없는데 열림")
except core.AppError as e:
    print("VBridger 없음 →", str(e).splitlines()[0])
STATE["vb"] = STATE["hr"] = True
try:
    core.open_source(cfg, names=["Old1", "Old2", "Old3", "FaceAngleX"]); raise SystemExit("이름이 다 다른데 열림")
except core.AppError as e:
    print("이름 바뀜 →", str(e).splitlines()[0]); assert "다시 녹화" in str(e)

# 4) 녹화 → 학습 → 실행
rec = core.RecordSession(cfg)
for lab, st, n in [("neutral", "n", 160), ("talking", "talk", 160), ("xd_face", "xd", 120), ("big_smile", "smile", 120),
                   ("sad", "sad", 120), ("pout", "pout", 120), ("talking", "talk", 120), ("neutral", "n", 120)]:
    STATE["s"] = st; rec.start(lab)
    for _ in range(n):
        rec.step()
    rec.stop(); rec.step()
rec.close()
print("녹화 수:", core.sample_counts())
assert (core.SRC_DIR / "samples.csv").exists()
r = core.train_model(cfg)
print("학습:", r["counts"])

plan = [("n", 1.5), ("smile", 2.5), ("n", 1.5), ("talk+smile", 2.5), ("n", 1.5), ("pout", 3.0), ("n", 1)]
log_states = []


def driver():
    for st, sec in plan:
        STATE["s"] = st; time.sleep(sec)
    STATE["s"] = "END"


threading.Thread(target=driver, daemon=True).start()
sess = core.LiveSession(cfg, hotkeys=False)
while STATE["s"] != "END":
    s = sess.step()
    if s:
        log_states.append((STATE["s"], tuple(s["active"]), s["face"]))
sess.close()


def active_in(st, lab):
    xs = [lab in a for s, a, _ in log_states if s == st]
    return sum(xs) / max(1, len(xs))


print(f"웃음 중 big_smile 켜짐 {active_in('smile', 'big_smile'):.0%} · 말하며 웃기 {active_in('talk+smile', 'big_smile'):.0%} "
      f"· 입 내밀기 중 pout {active_in('pout', 'pout'):.0%} · 무표정 중 big_smile {active_in('n', 'big_smile'):.0%}")
assert all(f for _, _, f in log_states), "VTS 얼굴 인식이 꺼져 있어도 계속 동작"
assert active_in("smile", "big_smile") > .5 and active_in("pout", "pout") > .4 and active_in("n", "big_smile") < .15
assert "AutoTailWag" in vts.params
# 실행 중 VTS 커스텀 목록에 자기 파라미터(AutoTailWag 등)가 생겨도 입력으로 안 들어감
info = core.check_vts(cfg)
assert any(n == "AutoTailWag" for n, _ in info["custom_inputs"]) and "AutoTailWag" not in info["vbridger_inputs"]
# VBridger가 없으면(auto) 다른 플러그인 값만, 자기 것은 제외
d = [{"name": "AutoTailWag", "addedBy": cfg["vts"]["plugin_name"]}, {"name": "HeartRate", "addedBy": "vts-heartrate"}]
assert [p["name"] for p in core.select_custom_inputs(d, cfg)] == ["HeartRate"]

# 5) 문제 보고 정보에 받은 값이 들어감
txt = core.diagnostics(cfg)
line = [l for l in txt.splitlines() if l.startswith("입력 확인")]
print(line[0]); print([l for l in txt.splitlines() if "받은 값" in l][0][:140])
assert line and "VBridger" in txt and "→" in txt
print("VBRIDGER OK")
