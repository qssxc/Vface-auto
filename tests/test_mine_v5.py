import json, re, glob, types
from helpers import *
core.CONFIG_PATH = Path("/tmp/app_webcam/config.json"); core.DATA_ROOT = Path("/tmp/app_webcam/data"); core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
cfg = core.load_config()
names = core.samples_header_names()
# 5분 가짜 방송: 과장 표정(xd) 4번 + 학습에 없던 새 표정(puff 대용: cheekPuff) 4번
def frame2(st, t):
    if st == "puff":
        v = bs_frame("n", t); v[IX["cheekPuff"]] = .85; v[IX["mouthRollLower"]] = .6; v[IX["browOuterUpLeft"]] = v[IX["browOuterUpRight"]] = .6; return v
    return bs_frame(st, t)
T = 9000; state = ["talk" if (i // 240) % 2 else "n" for i in range(T)]
truth = []
for s0, st in [(600,"xd"),(2400,"xd"),(4800,"xd"),(7500,"xd"),(1200,"puff"),(3900,"puff"),(5700,"puff"),(8200,"puff")]:
    for i in range(s0, s0 + 60): state[i] = st
    truth.append((s0, s0 + 60, st))
sess = core.STREAMS_DIR / "20261127_200000"; (sess / "thumbs").mkdir(parents=True, exist_ok=True)
import cv2
with open(sess / "frames.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(core.STREAM_META + names)
    for i in range(T):
        w.writerow([i, f"{i/30:.3f}", 1, int(i == 3910)] + [f"{x:.4f}" for x in frame2(state[i], i / 30)])
        if i % 6 == 0: cv2.imwrite(str(sess / "thumbs" / f"{i}.jpg"), np.zeros((120, 160, 3), np.uint8))
out = core.mine(cfg, sessions=["20261127_200000"], open_browser=False)
data = json.loads(re.search(r"const DATA = (.*);\n", out.read_text(encoding="utf-8")).group(1).replace("<\\/", "</"))
what = lambda ep: [st for a, b, st in truth if ep["start"] < b and ep["end"] > a] or ["평상시"]
for sec in data["label_sections"]:
    if sec["items"]: print(sec["label"], [(e["peak"], what(e)) for e in sec["items"]])
for c in data["clusters"]: print("패턴", c["id"] + 1, [what(e) for e in c["episodes"]])
dec = [{"id": e["id"], "session": e["session"], "start": e["start"], "end": e["end"], "label": "puff_cheeks"} for e in data["clusters"][0]["episodes"]]
Path("/tmp/review_v5.json").write_text(json.dumps({"version": 1, "review": data["review_id"], "decisions": dec}))
core.apply_review(cfg, "/tmp/review_v5.json")
print("config에 추가됨:", [l["name"] for l in json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["labels"]][-1])
