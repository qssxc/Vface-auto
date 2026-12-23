"""VBridger 입력: VTS 커스텀 입력 읽기 · 범위 정규화 · 자기 파라미터 제외 · 값 움직임으로 얼굴 판단
· 출력 이름이 바뀌면 안내 · 녹화 → 학습 → 실행 · 문제 보고 정보"""
import json, math, time
from helpers import *
from mock_vts import MockVTS

# VBridger 기본 설정이 만드는 것과 비슷한 출력 (이름, 최소, 최대)
VB = [("FaceAngleX", -30, 30), ("FaceAngleY", -30, 30), ("FaceAngleZ", -30, 30),
      ("EyeOpenLeft", 0, 1.5), ("EyeOpenRight", 0, 1.5), ("MouthSmile", -1, 1), ("MouthOpen", 0, 1),
      ("JawOpen", 0, 1), ("MouthPuckerWiden", -1, 1), ("BrowInnerUp", 0, 1), ("BrowLeftY", -1, 1),
      ("BrowRightY", -1, 1), ("CheekPuffC", 0, 1), ("MouthPressLipOpen", -1, 1)]
VB_RANGE = {n: (lo, hi) for n, lo, hi in VB}


def vb_raw(state, t):
    # 고개는 녹화 한 번(2.4초)에 한 바퀴 넘게 움직여요. 더 느리면 표정마다 고개 각도가 한쪽으로 쏠려 학습돼서 결과가 매번 달라져요.
    v = {"FaceAngleX": 6 * math.sin(t * 5), "FaceAngleY": 3 * math.sin(t * 3.5), "FaceAngleZ": rng.normal(0, 1),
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

plan = [("n", 2.0), ("smile", 2.5), ("n", 2.0), ("talk+smile", 2.5), ("n", 2.0), ("pout", 3.0), ("n", 2.0)]
WANT = {"smile": "big_smile", "talk+smile": "big_smile", "pout": "pout"}
# 표정은 0.5초 창으로 보고 0.2초 이어져야 바뀌어서, 짓고 나서 켜질 때까지와 그만둔 뒤 꺼질 때까지 조금 걸려요.
# 그 시간을 '잘못 켜짐'으로 세지 않게, 켜지는 시간 · 꺼지는 시간 · 그 밖의 잘못 켜짐을 따로 재요.
# 시간은 받은 프레임으로 세요: 컴퓨터가 바빠서 멈춰도 프레임 사이는 GAP초까지만 세요 (평소 간격은 0.05초쯤).
ON_MAX, OFF_MAX, GAP = 1.5, 1.0, 0.1

sess = core.LiveSession(cfg, hotkeys=False)
segs = []           # [(상태, [(지은 뒤 흐른 시간, 켜진 표정)])]
limit = time.monotonic() + 90
for st, sec in plan:
    STATE["s"] = st
    seg, el, prev = [], 0.0, time.monotonic()
    while el < sec:
        assert time.monotonic() < limit, "실행이 너무 오래 걸려요"
        s = sess.step()
        if s:
            now = time.monotonic()
            el += min(now - prev, GAP); prev = now
            assert s["face"], "VTS 얼굴 인식이 꺼져 있어도 계속 동작"
            seg.append((el, tuple(s["active"])))
    segs.append((st, seg))
sess.close()

for st, seg in segs:
    if st in WANT:
        lab = WANT[st]
        on = next((t for t, a in seg if lab in a), None)
        after = [lab in a for t, a in seg if on is not None and t >= on]
        # 막 바뀐 직후에는 앞 표정이 남아 있을 수 없어요 (사이에 무표정이 있어요)
        stray = [(round(t, 2), a) for t, a in seg if set(a) - {lab}]
        print(f"{st}: {lab} 켜지기까지 {on if on is None else round(on, 2)}초, 그 뒤 켜져 있던 비율 {sum(after) / max(1, len(after)):.0%}")
        assert on is not None and on < ON_MAX, f"{st}: {lab}이(가) {ON_MAX}초 안에 켜지지 않았어요 ({on})"
        assert sum(after) / len(after) > .8, f"{st}: {lab}이(가) 켜졌다가 금방 꺼졌어요"
        assert not stray, f"{st}: 다른 표정이 잘못 켜졌어요: {stray[:5]}"
    else:
        off = max((t for t, a in seg if a), default=0.0)
        print(f"무표정: 앞 표정이 꺼지기까지 {off:.2f}초")
        assert off < OFF_MAX, f"무표정인데 {off:.2f}초에도 켜져 있어요"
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
