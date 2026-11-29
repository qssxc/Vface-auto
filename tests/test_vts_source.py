"""VTS 입력 소스: 녹화(RecordSession) → 학습 → 실행(LiveSession) + 명령(일시정지·모두 끄기·전환) + 표정 상태만으로 수동 감지"""
import json, threading, time
from helpers import *
from mock_vts import MockVTS

cfg = json.load(open(str(Path(__file__).resolve().parents[1] / "config.json")))
cfg["input"] = {"source": "vts", "vts_fps": 50}
cfg["labels"].append({"key": "6", "name": "head_tilt", "group": "pose", "action": {"type": "expression", "file": "Tilt.exp3.json"}})
cfg["motions"][2]["driven_by"] = "in:CheekPuff"      # 볼 부풀리면 귀 쫑긋 (VTS 입력값 직접 사용)
cfg["manual"] = {"enabled": True, "hold_sec": 2, "poll_sec": 0.2}
cfg["hotkeys"] = {"enabled": False}
setup_app("/tmp/app_vts", cfg)
cfg = core.load_config()
vts = MockVTS(port=8001)
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False, "Tilt.exp3.json": False}
STATE = {"s": "n"}
vts.inputs = lambda: vts_frame(STATE["s"], time.monotonic())

# 1) 녹화: 상태를 바꿔 가며 RecordSession으로 레이블 녹화
rec = core.RecordSession(cfg)
print("VTS 입력값:", rec.names)
assert "MousePositionX" not in rec.names and "FacePositionX" not in rec.names and "FaceAngleZ" in rec.names
for lab, st, n in [("neutral","n",160),("talking","talk",160),("xd_face","xd",120),("big_smile","smile",120),
                   ("sad","sad",120),("head_tilt","tilt",120),("pout","n",0),("talking","talk",120),("neutral","n",120)]:
    if not n: continue
    STATE["s"] = st; rec.start(lab)
    for _ in range(n): rec.step()
    rec.stop(); rec.step()
rec.close()
print("녹화 수:", core.sample_counts())
core.train_model(cfg)

# 2) 실행
plan = [("n", 1.5), ("tilt", 2.5), ("tilt+smile", 2.5), ("n", 2), ("puff", 1.5), ("smile", 3), ("n", 1)]
def driver():
    for st, sec in plan:
        STATE["s"] = st; time.sleep(sec)
    STATE["s"] = "END"
threading.Thread(target=driver, daemon=True).start()
sess = core.LiveSession(cfg, hotkeys=False)
t0 = time.monotonic(); marks = []; perk = []
cmds = {10.0: "toggle_triggers", 11.5: "toggle_triggers", 12.6: "user_off"}
while STATE["s"] != "END":
    s = sess.step()
    t = time.monotonic() - t0
    for ct in list(cmds):
        if t >= ct:
            c = cmds.pop(ct)
            if c == "user_off":
                print(f"[사용자 {t:4.1f}s] VTS에서 TailWag 표정을 직접 끔 (이벤트 없음 → 상태 확인으로 감지)")
                vts.user_set_expression("TailWag.exp3.json", False)
            else:
                print(f"[{t:4.1f}s] 명령: {c}"); sess.command(c)
    perk.append((t, s["values"].get("AutoEarPerk", 0)))
sess.close()
pk = max(v for t, v in perk if 8.5 < t < 10.0); base = max(v for t, v in perk if t < 1.5)
print(f"귀 쫑긋(in:CheekPuff): 볼 부풀렸을 때 최대 {pk:.1f} / 평소 {base:.1f}")
