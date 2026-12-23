"""0.9.8: 시간(초) 단위 통일·표정별 기준·쿨다운·이전 config/모델 자동 이전 (다른 테스트와 상관없이 돌아가요)"""
import joblib
from helpers import *

# 1) 0.9.7 이전 config → 초 단위로 자동 변환, 표정마다 공통값 옮기기
old = {"input": {"source": "vts"},
       "labels": [{"key": "0", "name": "neutral"}, {"key": "1", "name": "talking"},
                  {"key": "2", "name": "xd", "action": {"type": "expression", "file": "XD.exp3.json"}},
                  {"key": "3", "name": "ear", "group": "ear"}],
       "detection": {"on_threshold": 0.7, "off_threshold": 0.4, "hold_frames": 6, "min_active_sec": 0.8,
                     "smoothing": 0.5, "window_frames": 15},
       "mine": {"min_frames": 8, "max_gap": 10, "novel_min_frames": 15}}
setup_app("/tmp/app_timing", old)
cfg = core.load_config()
d, m = cfg["detection"], cfg["mine"]
print("변환된 감지 값:", {k: d[k] for k in ("hold_sec", "window_sec", "smoothing_sec", "cooldown_sec")})
assert "hold_frames" not in d and "window_frames" not in d and "smoothing" not in d
assert abs(d["hold_sec"] - 0.2) < 1e-9 and abs(d["window_sec"] - 0.5) < 1e-9 and 0.04 < d["smoothing_sec"] < 0.06
assert abs(m["min_sec"] - 8 / 30) < 1e-3 and abs(m["max_gap_sec"] - 10 / 30) < 1e-3 and abs(m["novel_min_sec"] - 0.5) < 1e-9
assert "min_frames" not in m and "novel_min_frames" not in m
xd = next(l for l in cfg["labels"] if l["name"] == "xd")
ear = next(l for l in cfg["labels"] if l["name"] == "ear")
assert (xd["on_threshold"], xd["off_threshold"], xd["cooldown_sec"]) == (0.7, 0.4, 0.0), xd
assert "on_threshold" not in ear      # 켤 것이 없는 표정은 기준 값이 필요 없어요
core.save_config(cfg); again = core.load_config()
assert again["detection"] == cfg["detection"], "두 번 불러와도 값이 그대로여야 해요"
print("표정별 기준:", core.trigger_settings(cfg)["xd"])

# 공통값을 바꾸면 공통값을 쓰던 표정만 따라가요
cfg["labels"].append({"key": "4", "name": "pout", "on_threshold": 0.9, "off_threshold": 0.5,
                      "action": {"type": "expression", "file": "Pout.exp3.json"}})
core.fill_defaults(cfg)
oldc = {k: cfg["detection"][k] for k in core.TRIGGER_KEYS}
cfg["detection"].update(on_threshold=0.8, cooldown_sec=2.0)
assert core.apply_common_triggers(cfg, oldc) is None
lab = {l["name"]: l for l in cfg["labels"]}
assert lab["xd"]["on_threshold"] == 0.8 and lab["xd"]["cooldown_sec"] == 2.0
assert lab["pout"]["on_threshold"] == 0.9 and lab["pout"]["cooldown_sec"] == 2.0
cfg["detection"].update(off_threshold=0.95)
assert core.apply_common_triggers(cfg, dict(oldc, on_threshold=0.8, cooldown_sec=2.0)) == "xd"
print("공통값 따라가기 OK")

# 2) 트리거: 수신 속도가 달라도 같은 시간에 켜지고 꺼져요
def run(fps, det, per=None, sched=None, secs=6.0):
    eng = core.TriggerEngine({"a": "face", "b": "face"}, det, per)
    out, n = [], int(secs * fps)
    for i in range(n):
        t = i / fps
        raw = sched(t)
        for ev in eng.update(raw, now=t):
            out.append((round(t, 2), ev))
    return out
det = dict(core.DEFAULT_CONFIG["detection"])
step = lambda t: {"a": 0.95 if 1.0 <= t < 3.0 else 0.05}
e30, e15, e10 = run(30, det, sched=step), run(15, det, sched=step), run(10, det, sched=step)
print("30fps:", e30, "| 15fps:", e15, "| 10fps:", e10)
on = lambda ev: next(t for t, e in ev if e == ("on", "a"))
off = lambda ev: next(t for t, e in ev if e == ("off", "a"))
for ev in (e15, e10):
    assert abs(on(ev) - on(e30)) <= 0.11 and abs(off(ev) - off(e30)) <= 0.11, ev
assert 1.1 <= on(e30) <= 1.4 and 3.1 <= off(e30) <= 3.4

# 이전 프레임 단위(hold 6프레임, 평활 0.5)와 30fps에서 같은 프레임에 켜져요
def old_engine(sched, fps=30):
    probs, cnt = 0.0, 0
    for i in range(int(6 * fps)):
        probs = 0.5 * sched(i / fps)["a"] + 0.5 * probs
        cnt = cnt + 1 if probs >= 0.75 else 0
        if cnt >= 6:
            return round(i / fps, 2)
old_det = core.fill_defaults({"labels": [], "detection": {"on_threshold": 0.75, "off_threshold": 0.45, "hold_frames": 6,
                                                         "min_active_sec": 0.8, "smoothing": 0.5}})["detection"]
assert abs(on(run(30, old_det, sched=step)) - old_engine(step)) <= 1 / 30 + 1e-9, (on(run(30, old_det, sched=step)), old_engine(step))
print("이전 버전과 켜지는 시각:", on(run(30, old_det, sched=step)), "vs", old_engine(step))

# 표정별 기준: a는 0.6에서, b는 0.9 기준이라 0.8로는 안 켜져요
both = lambda t: {"a": 0.0, "b": 0.8} if t < 2 else {"a": 0.7, "b": 0.0}
per = {"a": {"on_threshold": 0.6}, "b": {"on_threshold": 0.9}}
ev = run(30, det, per, both, 4)
print("표정별 기준:", ev)
assert ("on", "b") not in [e for _, e in ev] and ("on", "a") in [e for _, e in ev]

# 쿨다운: 꺼진 뒤 3초 동안은 다시 켜지지 않아요
blink = lambda t: {"a": 0.95 if (int(t * 2) % 2 == 0 and t < 8) else 0.0}   # 0.5초 켜고 0.5초 끄기 반복
det_fast = dict(det, min_active_sec=0.0)
no_cd = run(30, det_fast, None, blink, 8)
cd = run(30, det_fast, {"a": {"cooldown_sec": 3.0}}, blink, 8)
ons = lambda ev: [t for t, e in ev if e == ("on", "a")]
print("쿨다운 없음:", ons(no_cd), "| 쿨다운 3초:", ons(cd))
assert len(ons(cd)) < len(ons(no_cd))
offs = [t for t, e in cd if e == ("off", "a")]
for t_on in ons(cd)[1:]:
    assert t_on - max(o for o in offs if o < t_on) >= 3.0 - 1e-6

# 3) 시간 창: 30fps에서는 예전 15프레임 창과 똑같고, 15fps에서도 0.5초를 봐요
F = rng.random((90, 4)); t30 = np.arange(90) / 30
assert np.allclose(core.window_features(F, 0.5, t30), core.window_features(F, 15))
t15 = np.arange(90) / 15
assert np.allclose(core.window_features(F, 0.5, t15), core.window_features(F, 8))
ow = core.OnlineWindow(0.5)
for i in range(40):
    x = ow.push(F[i], now=i / 15)
assert len(ow.buf) == 8 and np.allclose(x, core.window_features(F[:40], 8)[-1])
print("시간 창 OK (30fps=15프레임, 15fps=8프레임)")

# 4) 0.9.7 이전 모델(창 길이를 프레임으로만 저장)도 그대로 불러와요
core.SRC_DIR.mkdir(parents=True, exist_ok=True)
joblib.dump({"version": 3, "detectors": None, "features": ["a"], "window": 15, "source": core.SOURCE}, core.MODEL_PATH)
b = core.load_model()
assert abs(b["window_sec"] - 0.5) < 1e-9 and b["fps"] == 30.0
joblib.dump({"version": 2, "detectors": None, "features": ["a"], "window": 15, "source": core.SOURCE}, core.MODEL_PATH)
try:
    core.load_model(); raise SystemExit("버전 2 모델은 다시 학습하라고 해야 해요")
except core.AppError:
    pass
print("이전 모델 호환 OK")
print("모두 통과")
