"""0.9.8 방송 후보 찾기: 끊김 앞뒤 버리기 · 평소 얼굴 빼기 · 패턴 순서 · 머리 필터 · 긴 구간 · 구간 단위 새로움 기준"""
import json, re
from helpers import *

cfg0 = {"input": {"source": "webcam"}, "hotkeys": {"enabled": False},
        "labels": [{"key": "0", "name": "neutral"}, {"key": "1", "name": "talking"},
                   {"key": "2", "name": "xd_face", "action": {"type": "expression", "file": "XD.exp3.json"}},
                   {"key": "3", "name": "big_smile", "allow_talking": True, "action": {"type": "expression", "file": "Smile.exp3.json"}}]}
setup_app("/tmp/app_minef", cfg0)
cfg = core.load_config()
names = list(N)
write_samples(core.DATA_PATH, [("neutral", "n", 300), ("talking", "talk", 300), ("xd_face", "xd", 150),
                               ("big_smile", "smile", 150), ("neutral", "n", 200), ("talking", "talk", 200),
                               ("xd_face", "xd", 120), ("big_smile", "smile", 120)], bs_frame, names)
core.train_model(cfg)

def frame(st, t):
    v = bs_frame("talk" if "talk" in st else ("xd" if st == "xd" else "n"), t)
    if st == "look":      # 옆 모니터 보기 (녹화 안 한 흔한 행동)
        v[IX["eyeLookOutLeft"]] = v[IX["eyeLookInRight"]] = .8; v[IX["browDownLeft"]] = .4
    if st == "puff":      # 가끔 반복되는 새 표정 (두 방송에 3번씩)
        v[IX["cheekPuff"]] = .85; v[IX["mouthRollLower"]] = .6; v[IX["browOuterUpLeft"]] = v[IX["browOuterUpRight"]] = .6
    if st == "tic":       # 한 방송에서만 자주 나온 버릇
        v[IX["mouthLeft"]] = .8; v[IX["cheekSquintLeft"]] = .7; v[IX["noseSneerLeft"]] = .6
    if st == "lean":      # 자세가 바뀌어 오래 이어진 얼굴
        v[IX["eyeLookUpLeft"]] = v[IX["eyeLookUpRight"]] = .7; v[IX["browDownLeft"]] = v[IX["browDownRight"]] = .7
        v[IX["mouthPressLeft"]] = v[IX["mouthPressRight"]] = .6
    return v

GARBAGE = np.zeros(len(N)); GARBAGE[[IX["jawOpen"], IX["eyeBlinkLeft"], IX["browInnerUp"], IX["mouthFunnel"]]] = .9
T = 9000
def make_session(name, events, losses):
    state = ["talk" if (i // 240) % 2 else "n" for i in range(T)]
    truth = []
    for s0, st, n in events:
        for i in range(s0, s0 + n): state[i] = st
        truth.append((s0, s0 + n, st))
    face = np.ones(T, bool); frozen = np.zeros(T, bool)
    for s0 in losses:      # 1초 동안 값이 멈춘 채 face=1, 그다음 2초 얼굴 없음
        frozen[s0:s0 + 30] = True; face[s0 + 30:s0 + 90] = False
        truth.append((s0, s0 + 30, "frozen"))
    sess = core.STREAMS_DIR / name; (sess / "thumbs").mkdir(parents=True, exist_ok=True)
    with open(sess / "frames.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(core.STREAM_META + names)
        for i in range(T):
            if not face[i]:
                w.writerow([i, f"{i/30:.3f}", 0, 0] + [""] * len(names)); continue
            v = GARBAGE if frozen[i] else frame(state[i], i / 30)
            w.writerow([i, f"{i/30:.3f}", 1, 0] + [f"{x:.4f}" for x in v])
    return truth

def plan(events, losses):
    """특별한 일과 끊김 사이 빈 곳에 '옆 모니터 보기'를 2.5초씩 채워요 (서로, 그리고 끊김 앞뒤 1초와 겹치지 않게)."""
    busy = [(s0 - 40, s0 + n + 40) for s0, _, n in events] + [(s0 - 40, s0 + 90 + 40) for s0 in losses]
    out = list(events)
    for s0 in range(60, T - 120, 300):
        if all(s0 + 75 <= a or s0 >= b for a, b in busy):
            out.append((s0, "look", 75))
    assert sum(1 for e in out if e[1] == "look") >= 18
    return out
L1, L2 = [2560, 4660, 7360, 8560], [2260, 3660, 6260, 8760]
truth = {
    "20261201_200000": make_session("20261201_200000",
        plan([(800, "puff", 60), (3500, "puff", 60), (6600, "puff", 60), (2000, "xd", 60)]
             + [(1300 + k * 600, "tic", 30) for k in range(10) if k not in (2, 5, 10)], L1), L1),
    "20261202_200000": make_session("20261202_200000",
        plan([(1000, "puff", 60), (4200, "puff", 60), (7900, "puff", 60), (5000, "lean", 450)], L2), L2),
}
for s, tr in truth.items():   # 이벤트끼리 겹치지 않게 만들었는지 확인
    tr = sorted(tr)
    for (a0, a1, x), (b0, b1, y) in zip(tr, tr[1:]):
        assert a1 <= b0, (s, x, a0, a1, y, b0)

out = core.mine(cfg, open_browser=False)
data = json.loads(re.search(r"const DATA = (.*);\n", out.read_text(encoding="utf-8")).group(1).replace("<\\/", "</"))
def what(ep):
    hit = [st for a, b, st in truth[ep["session"]] if ep["start"] < b and ep["end"] > a]
    return hit or ["평상시"]
for sec in data["label_sections"]:
    if sec["items"]: print(sec["label"], [what(e) for e in sec["items"]])
for c in data["clusters"]:
    print("패턴", c["id"] + 1, f"방송 {c['sessions']}개, 1시간 {c['per_hour']}번:", [what(e)[0] for e in c["episodes"]])

# 1) 값이 멈춘 1초(얼굴 놓치기 직전)는 어떤 후보에도 안 들어가요
all_eps = [e for sec in data["label_sections"] for e in sec["items"]] + [e for c in data["clusters"] for e in c["episodes"]]
assert not any("frozen" in what(e) for e in all_eps), "끊김 직전 구간이 후보가 됐어요"
# 2) 평소 얼굴(옆 모니터 보기)은 새 패턴이 아니에요
for c in data["clusters"]:
    kinds = [what(e)[0] for e in c["episodes"]]
    assert kinds.count("look") * 2 < len(kinds), f"평소 행동이 새 패턴이 됐어요: {kinds}"
# 3) 두 방송에 걸쳐 나온 puff가 첫 번째, 한 방송의 버릇보다 앞
first = [what(e)[0] for e in data["clusters"][0]["episodes"]]
assert first.count("puff") >= 4 and data["clusters"][0]["sessions"] == 2, first
# 5) 너무 긴 구간(자세 변화)은 새 패턴에서 빠져요
for c in data["clusters"]:
    for e in c["episodes"]:
        assert e["t1"] - e["t0"] <= cfg["mine"]["max_episode_sec"] + 0.1, e
assert not any(what(e)[0] == "lean" for c in data["clusters"] for e in c["episodes"]), "긴 자세 변화가 새 패턴이 됐어요"
print("후보 찾기 필터 OK")

# 이전 순서(크기순)였다면 버릇(tic, 한 방송 10번)이 puff보다 앞이었을 거예요
fake = [{"episodes": [{"session": "A"}] * 10, "marked": 0}, {"episodes": [{"session": "A"}] * 3 + [{"session": "B"}] * 3, "marked": 0},
        {"episodes": [{"session": "B"}] * 2, "marked": 1}]
order = core.cluster_order(fake, {"A": 1.0, "B": 1.0}, 6)
assert [len(c["episodes"]) for c in order] == [2, 6, 10], [len(c["episodes"]) for c in order]

# 8) 새로움 기준: 실제 녹화처럼 이웃 프레임이 서로 닮은(천천히 변하는) 데이터에서,
#    예전 8:2 자르기는 거리가 작게 나오고 구간 단위로 떼어 두면 그보다 크게 나와요
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler
import random as _r
g = np.random.default_rng(1)
def drift_seg(base, n):
    walk = np.cumsum(g.normal(0, .02, (n, 6)), 0)          # 녹화마다 다른 느린 흔들림
    return base + walk - walk.mean(0) + g.normal(0, .005, (n, 6))
dn = [f"v{i}" for i in range(6)]
bases = {"neutral": np.full(6, .2), "talking": np.r_[.2, .6, .2, .2, .2, .2], "xd": np.r_[.9, .2, .2, .8, .2, .2]}
dsegs = [(l, drift_seg(b0, 300)) for l, b0 in bases.items() for _ in range(2)]
w = 15; cols = list(range(12))
Xk = core.build_dataset(dsegs, cfg, w, False, _r.Random(0), dn)[0]
sc = StandardScaler().fit(Xk)
th_new = core.novelty_threshold(dsegs, cfg, w, _r.Random(0), dn, cols, sc, cfg["mine"], 30)
tr = [(l, F[:240]) for l, F in dsegs]; te = [(l, F[240:], w - 1) for l, F in dsegs]
d_old = NearestNeighbors(n_neighbors=1).fit(sc.transform(core.build_dataset(tr, cfg, w, False, _r.Random(0), dn)[0])).kneighbors(
    sc.transform(core.build_dataset(te, cfg, w, False, _r.Random(0), dn)[0]), 1)[0][:, 0]
th_old = float(np.percentile(d_old, 99))
print(f"새로움 기준: 구간 단위 {th_new:.2f} / 예전 8:2 {th_old:.2f}")
assert th_new > th_old * 1.1
A, B = core.heldout_parts([("x", np.zeros((200, 3)))], 15, 60)
assert [len(p[1]) for p in A] == [60, 60] and [len(p[1]) for p in B] == [60, 20] and all(p[2] == 14 for p in A + B)

# 4) 머리 값: 특징에서 빠지고, 크게 돌아간 구간만 걸러요 (VTS·VBridger 이름)
assert core.head_indices(["FaceAngleX", "FacePositionY", "MouthSmile", "HeadRotY", "EyeOpenLeft", "BodyAngleZ"]) == [0, 1, 3, 5]
hn = ["FaceAngleX", "MouthSmile"]
n = 900; t = np.arange(n) / 30
H = np.zeros((n, 2)); H[:, 0] = 3 * np.sin(t * .7) + rng.normal(0, .3, n); H[:, 1] = .5
H[400:490, 0] = 35                     # 3초 동안 옆으로 크게 돌림
H[700:715, 0] = np.linspace(0, 25, 15)  # 빠르게 돌렸다가
H[715:730, 0] = np.linspace(25, 0, 15)  # 돌아옴
usable = np.ones(n, bool)
X = core.stream_window_features(H, usable, t, 0.5)
busy = core.head_busy(H, X, [0], usable, t, 0.5, cfg["mine"], hn)
print("머리 필터: 크게 돌림", busy[410:480].mean(), "빠르게 움직임", busy[705:725].mean(), "평소", busy[100:350].mean())
assert busy[410:480].all() and busy[705:725].mean() > .8 and busy[100:350].mean() < .05

# 1) 끊김 처리 단위 확인: 값이 멈춘 구간 + 앞뒤 1초, 다시 잡힌 뒤 0.5초 쉬기
F = rng.random((300, 3)); face = np.ones(300, bool); tt = np.arange(300) / 30
F[100:130] = F[99]; face[130:160] = False
u = core.usable_mask(F, face, tt, cfg["mine"])
assert not u[69:190].any() and u[:68].all() and u[191:].all(), np.where(~u)[0][[0, -1]]
j = core.judge_mask(u, tt, 0.5)
assert not j[191:205].any() and j[206:].all() and not j[:15].any()
print("끊김 앞뒤 버리기 OK:", int((~u).sum()), "프레임")
print("모두 통과")
