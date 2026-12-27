"""VBridger 입력: VTS 기본 얼굴 값 + 커스텀 값 읽기 · 커스텀만 범위 정규화 · 자기 파라미터 제외 · 값 움직임으로 얼굴 판단
· VBridger를 멈췄을 때(VTS 자체 카메라가 켜져 있어도 속지 않기) · 출력 이름이 바뀌면 안내 · 녹화 → 학습 → 실행 · 문제 보고 정보

실제 VBridger처럼 값이 두 곳으로 나뉘어요: 이름이 VTS 기본 입력과 같은 값(웃음·눈·눈썹·고개)은 기본 입력으로,
나머지만 커스텀 입력으로 들어와요. 여기서 웃음은 기본 입력에만 나타나요 (커스텀 값만 읽으면 못 알아봐요)."""
import json, math, time
from helpers import *
from mock_vts import MockVTS, DEFAULT_INPUTS

# 실제 VBridger가 만드는 커스텀 입력 15개 (이름, 최소, 최대)
VB = [("BodyAngleX", -50, 50), ("BodyAngleY", -50, 50), ("BodyAngleZ", -50, 50),
      ("BodyPositionX", -15, 15), ("BodyPositionY", -5, 5), ("BodyPositionZ", -10, 10),
      ("BrowInnerUp", 0, 1), ("EyeSquintL", 0, 1), ("EyeSquintR", 0, 1), ("JawOpen", 0, 1), ("MouthFunnel", 0, 1),
      ("MouthShrug", 0, 1), ("MouthPucker", -1, 1), ("MouthPressLipOpen", -1.3, 1.3), ("VBridgerFaceFound", 0, 1)]
VB_RANGE = {n: (lo, hi) for n, lo, hi in VB}
CUSTOM = [n for n, _, _ in VB]
# VBridger가 채우는 VTS 기본 얼굴 값 18개. 나머지 기본 입력(마이크·손·마우스·얼굴 위치)은 배우지 않아요
FACE = sorted(n for n in DEFAULT_INPUTS if not n.startswith(("Voice", "Hand", "BothHands", "Mouse", "FacePosition")))
assert len(FACE) == 18


def vb_raw(state, t):
    """VBridger가 보내는 값: (VTS 기본 입력으로 가는 것, 커스텀 입력으로 가는 것)"""
    # 고개는 녹화 한 번(2.4초)에 한 바퀴 넘게 움직여요. 더 느리면 표정마다 고개 각도가 한쪽으로 쏠려 학습돼서 결과가 매번 달라져요.
    f = {n: rng.normal(0, .02) for n in FACE}
    f.update(FaceAngleX=6 * math.sin(t * 5), FaceAngleY=3 * math.sin(t * 3.5), FaceAngleZ=rng.normal(0, 1),
             EyeOpenLeft=1 + rng.normal(0, .04), EyeOpenRight=1 + rng.normal(0, .04), MouthSmile=.5 + rng.normal(0, .04),
             MouthOpen=abs(rng.normal(0, .02)), Brows=.5 + rng.normal(0, .04), BrowLeftY=.5 + rng.normal(0, .04),
             BrowRightY=.5 + rng.normal(0, .04))
    c = {n: rng.normal(0, .02) for n in CUSTOM}
    c.update(BodyAngleX=4 * math.sin(t * 5), BodyAngleY=2 * math.sin(t * 3.5), VBridgerFaceFound=1.0)
    if "talk" in state:
        o = abs(math.sin(t * 9 + R.random()))
        f["MouthOpen"] = .1 + .7 * o; c["JawOpen"] = .1 + .6 * o; c["MouthPressLipOpen"] = .6 * o - .2
    if "smile" in state:                        # 커스텀 쪽에는 아무 흔적이 없어요
        f["MouthSmile"] = .95; f["EyeOpenLeft"] = f["EyeOpenRight"] = .55
    if "xd" in state:
        f["EyeOpenLeft"] = f["EyeOpenRight"] = .03; f["MouthOpen"] = .8; f["MouthSmile"] = .85; c["JawOpen"] = .7
    if "pout" in state:                         # 커스텀 쪽에만 있는 값도 배워요
        c["MouthPucker"] = .85; c["MouthFunnel"] = .5
    if "sad" in state:
        f["MouthSmile"] = .1; f["Brows"] = f["BrowLeftY"] = f["BrowRightY"] = .15; c["BrowInnerUp"] = .8
    return f, {k: min(max(x, VB_RANGE[k][0]), VB_RANGE[k][1]) for k, x in c.items()}


cfg = json.load(open(str(Path(__file__).resolve().parents[1] / "config.json")))
cfg["input"] = {"source": "vbridger", "vts_fps": 50}
cfg["motions"][2]["driven_by"] = "in:CheekPuff"
cfg["manual"] = {"enabled": False}
cfg["hotkeys"] = {"enabled": False}
setup_app("/tmp/app_vbridger", cfg)
cfg = core.load_config()
assert core.SOURCE == "vbridger" and core.SRC_DIR.name == "vbridger"

vts = MockVTS(port=8001)
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False}
vts.face_found = False                        # VTS 자체 트래킹은 꺼져 있음 (아이폰은 VBridger에 연결)
STATE = {"s": "n", "frozen": None, "stopped": False, "vb": True, "hr": True, "cam": False}


def current():
    return STATE["frozen"] or vb_raw(STATE["s"], time.monotonic())


def inputs():
    out = {n: 0.0 for n in DEFAULT_INPUTS}    # 아무도 안 보내는 기본 입력은 기본값 그대로
    out.update(VoiceVolume=R.random(), VoiceFrequency=R.random(), MousePositionX=R.random())   # 얼굴이 없어도 움직이는 값
    if STATE["cam"]:                          # VTS 자체 카메라. VBridger가 보내는 동안은 그 값이 덮어써요 (VTS 규칙)
        out.update(vb_raw("smile", time.monotonic())[0])
    if STATE["vb"] and not STATE["stopped"]:
        out.update(current()[0])
    return out


def custom():
    out = [{"name": "HeartRate", "addedBy": "vts-heartrate", "value": 72, "min": 0, "max": 200}] if STATE["hr"] else []
    if not STATE["vb"]:
        return out
    raw = {n: 0.0 for n in CUSTOM} if STATE["stopped"] else current()[1]
    out += [{"name": n, "addedBy": "VBridger", "value": raw[n], "min": lo, "max": hi} for n, lo, hi in VB]
    return out


vts.inputs, vts.custom = inputs, custom

# 1) 마법사·목록: 기본 얼굴 값 + VBridger 커스텀 값. 다른 플러그인·마이크·손·마우스·얼굴 위치 값은 제외
info = core.check_vts(cfg)
print("VBridger 감지:", info["vbridger_found"], "받는 값", len(info["vbridger_inputs"]))
assert info["vbridger_found"] and info["vbridger_sending"] and sorted(info["vbridger_custom"]) == sorted(CUSTOM)
assert sorted(info["vbridger_inputs"]) == sorted(FACE + CUSTOM)
hk, ex, listed = core.list_vts(cfg)
assert sorted(listed) == sorted(FACE + CUSTOM)

# 2) 소스: 이름, 기본 값은 원래 숫자 · 커스텀 값만 0~1, 얼굴 판단
src = core.open_source(cfg)
assert isinstance(src, core.VBridgerSource) and sorted(src.names) == sorted(FACE + CUSTOM), src.names
vals = []
for _ in range(60):
    img, f = src.read()
    assert f is not None, "VTS가 '얼굴 없음'이어도 값이 움직이면 얼굴 있음"
    vals.append(f)
vals = np.array(vals)
ix = {n: i for i, n in enumerate(src.names)}
cv = vals[:, [ix[n] for n in CUSTOM]]
assert cv.min() >= 0 and cv.max() <= 1, "커스텀 값은 모두 0~1로 정규화"
assert abs(vals[:, ix["BodyAngleZ"]].mean() - .5) < .05 and abs(vals[:, ix["MouthPucker"]].mean() - .5) < .05
assert abs(vals[:, ix["MouthSmile"]].mean() - .5) < .05 and abs(vals[:, ix["EyeOpenLeft"]].mean() - 1) < .05
assert np.ptp(vals[:, ix["FaceAngleX"]]) > 5, "고개는 도 단위 그대로 (방송 후보 찾기의 머리 필터가 도로 봐요)"
sp = [src.names[i] for i in core.speech_indices(src.names)]
print("말할 때 쓰는 값:", sp)
assert {"MouthOpen", "MouthX", "JawOpen", "MouthPressLipOpen"} <= set(sp) and not {"MouthSmile", "EyeOpenLeft"} & set(sp)

STATE["frozen"] = vb_raw("n", 0)                                    # 얼굴을 놓쳐서 값이 멈춤 (마이크 값은 계속 움직여요)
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
# VBridger를 멈추면 1초 뒤 VTS가 값을 모두 기본값(0)으로 되돌려요. 눈 값 0을 '눈 감은 얼굴'로 내보내면 안 돼요
# (표정이 '눈 감기' 하나뿐이면 이 값으로 확률이 0.9까지 나와서, 멈출 때마다 잘못 켜져요)
STATE["stopped"] = True
assert all(src.read()[1] is None for _ in range(10)), "기본값으로 돌아간 값은 얼굴이 아니에요"
STATE["stopped"] = False
assert src.read()[1] is not None, "다시 보내기 시작하면 바로 얼굴 있음"


def faces(sec):
    out, end = [], time.monotonic() + sec
    while time.monotonic() < end:
        out.append(src.read()[1] is not None)
    return out


# VTS 자체 카메라가 켜져 있으면 VBridger를 꺼도 웃음·눈 값은 계속 움직이고, VBridger가 만든 값은 이름만 남아요.
# 그 얼굴을 VBridger 값으로 알고 배우거나 표정을 켜면 안 돼요
STATE["cam"] = vts.face_found = True
assert all(faces(.3)) and src.why == "" and src.defaults["MouthSmile"] < .8, "둘 다 켜져 있으면 VBridger 값을 써요"
core._recent.clear()
STATE["stopped"] = True
assert not any(faces(1.5)), "VTS 카메라의 얼굴은 VBridger 값이 아니에요"
assert src.defaults["MouthSmile"] > .9, "(이때 VTS 기본 값은 카메라를 따라 움직이고 있어요)"
print("VBridger는 꺼지고 VTS 카메라만 →", src.why)
assert all(x in src.why for x in ("값이 안 와요", "VTS 자체 트래킹", "Start Sending"))
info = core.check_vts(cfg)
assert info["vbridger_found"] and not info["vbridger_sending"] and info["face_found"]
STATE["stopped"] = False
assert all(faces(.2)) and src.why == ""
said = [l for l in core.recent_log(50) if "VBridger에서 값이" in l]
assert len(said) == 2 and "[경고]" in said[0] and "이제" in said[1], said
STATE["frozen"] = vb_raw("n", 0)               # VBridger가 얼굴을 놓쳐 같은 값만 보내면, VTS 카메라에 얼굴이 보여도 얼굴 없음
seen = faces(1.6)
assert seen[0] and not seen[-1] and "그대로예요" in src.why, (seen[-1], src.why)
STATE["frozen"] = None; STATE["cam"] = vts.face_found = False
assert src.read()[1] is not None
rest = [{"name": n, "value": 0.0, "defaultValue": 0.0} for n, *_ in VB]     # 입을 다물고 가만히 있으면 거의 모두 0일 수 있어요
assert not core.is_sending(rest) and core.is_sending(rest[:-1] + [dict(rest[-1], value=1.0)]), "하나라도 기본값이 아니면(VBridgerFaceFound=1) 보내는 중"
src.close()

# 3) VBridger가 없을 때 / 출력 이름이 바뀌었을 때 / 예전 모델
STATE["vb"] = False
core._recent.clear()
s2 = core.open_source(cfg)                     # VBridger가 없으면 다른 플러그인 값 + 경고
assert sorted(s2.names) == sorted(FACE + ["HeartRate"]) and any("못 찾아서" in l for l in core.recent_log(20)); s2.close()
STATE["hr"] = False
try:
    core.open_source(cfg); raise SystemExit("커스텀 입력이 하나도 없는데 열림 (VTS 기본 값은 늘 있어요)")
except core.AppError as e:
    print("VBridger 없음 →", str(e).splitlines()[0])
STATE["vb"] = STATE["hr"] = True
try:                                            # VTS 기본 값 18개는 그대로여도, VBridger 설정이 바뀐 건 알아채요
    core.open_source(cfg, names=FACE + ["Old1", "Old2", "Old3", "JawOpen"]); raise SystemExit("이름이 다 다른데 열림")
except core.AppError as e:
    print("이름 바뀜 →", str(e).splitlines()[0]); assert "다시 녹화" in str(e) and "3/4" in str(e)
core._recent.clear()
s3 = core.open_source(cfg, names=CUSTOM)        # 0.9.8까지 학습한 모델: 그때 배운 값만 그대로 받아요
assert s3.names == CUSTOM and len(s3.read()[1]) == len(CUSTOM)
assert any("예전에 학습한 모델" in l for l in core.recent_log(20)); s3.close()

# 4) 녹화 → 학습 → 실행
rec = core.RecordSession(cfg)
STATE["stopped"] = STATE["cam"] = vts.face_found = True      # VBridger를 켜지 않고 녹화를 누르면: 한 줄도 저장하지 않고 까닭을 알려 줘요
rec.start("neutral")
for _ in range(40):
    s = rec.step()
    assert not s["face"] and s["counts"]["neutral"] == 0 and "값이 안 와요" in s["why"]
rec.stop(); rec.step()
STATE["stopped"] = STATE["cam"] = vts.face_found = False
for lab, st, n in [("neutral", "n", 160), ("talking", "talk", 160), ("xd_face", "xd", 120), ("big_smile", "smile", 120),
                   ("sad", "sad", 120), ("pout", "pout", 120), ("talking", "talk", 120), ("neutral", "n", 120)]:
    STATE["s"] = st; rec.start(lab)
    for _ in range(n):
        rec.step()
    rec.stop(); rec.step()
rec.close()
print("녹화 수:", core.sample_counts())
assert sorted(core.samples_header_names()) == sorted(FACE + CUSTOM)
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
face = [l for l in txt.splitlines() if "얼굴 값 18개" in l]
print(line[0]); print(face[0][:140]); print([l for l in txt.splitlines() if "받은 값" in l][0][:140])
assert "VBridger가 보내는 중=True" in line[0] and "→" in txt and "MouthSmile=" in face[0]
print("VBRIDGER OK")
