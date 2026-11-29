"""웹캠 소스: v4 데이터 이전 → 학습 → 실시간 + 수동 조작 감지 (가짜 VTS)"""
import json, threading, time
from helpers import *
from mock_vts import MockVTS

cfg = json.load(open(str(Path(__file__).resolve().parents[1] / "config.json")))
cfg["labels"][3]["action"] = {"type": "hotkey", "name": "PoutKey", "toggle_off": True}   # 도구가 누르는 핫키도 섞기
cfg["manual"] = {"enabled": True, "hold_sec": 3, "poll_sec": 0.3}
cfg["input"]["source"] = "webcam"
cfg["hotkeys"] = {"enabled": False}
cfg["detection"]["on_threshold"] = 0.7
app = setup_app("/tmp/app_webcam", cfg)
# v4 이전 배치(data/ 바로 아래, segment 없는 v1 형식)로 만들어 두기
write_samples(core.DATA_ROOT / "samples.csv",
    [("neutral","n",400),("talking","talk",400),("xd_face","xd",200),("pout","pout",250),
     ("big_smile","smile",300),("sad","sad",300),("talking","talk",300),("neutral","n",300)], bs_frame, N, old_v1=True)
cfg = core.load_config()
assert (core.DATA_ROOT / "webcam" / "samples.csv").exists() and core.SOURCE == "webcam"
res = core.train_model(cfg)
print("학습 표정:", res["labels"])

vts = MockVTS()
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False}
vts.hotkeys = [{"name": "XDKey", "hotkeyID": "hkXD", "type": "ToggleExpression", "file": "XD.exp3.json"},
               {"name": "PoutKey", "hotkeyID": "hkPO", "type": "ToggleExpression", "file": "Pout.exp3.json"}]
SCHED = [("n", 2), ("smile", 4), ("n", 2), ("smile", 4), ("n", 1.5), ("pout", 2), ("n", 2)]
core.SOURCE_FACTORY = lambda c, names: FakeSource(SCHED, bs_frame, names)
sess = core.LiveSession(cfg, hotkeys=False)
t0 = time.monotonic()
timeline = []
def user():
    time.sleep(4.0); print(f"[사용자 {time.monotonic()-t0:4.1f}s] XDKey 누름 (XD 켬)"); vts.user_hotkey("XDKey")
    time.sleep(3.0); print(f"[사용자 {time.monotonic()-t0:4.1f}s] XDKey 누름 (XD 끔)"); vts.user_hotkey("XDKey")
threading.Thread(target=user, daemon=True).start()
while True:
    s = sess.step()
    if s is None: break
    timeline.append((time.monotonic() - t0, dict(vts.expr), s["active"], dict(s["blocked"])))
sess.close()

def at(sec):
    return min(timeline, key=lambda x: abs(x[0] - sec))
for sec in (3.5, 4.5, 6.5, 7.5, 9.0, 10.5, 12.5, 14.5, 15.5, 17.4):
    t, ex, act, bl = at(sec)
    on = [f.split(".")[0] for f, a in ex.items() if a]
    print(f"{t:5.1f}s  VTS 켜진 표정: {str(on or '-'):<18}  도구 활성: {str(act or '-'):<14}  양보: {({g: round(v,1) for g,v in bl.items()}) or '-'}")
manual_logs = [x for x in timeline]
print("주입 횟수:", len(vts.injects), "| 생성 파라미터:", list(vts.params))
