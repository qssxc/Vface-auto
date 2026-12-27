"""예전(0.9.8까지) VBridger 데이터: 커스텀 값만 있던 녹화는 지우지 않고 따로 두고 다시 녹화하게 안내, 예전 모델은 계속 사용,
예전 방송 녹화는 후보 찾기·반영에서 빼기. VTS 없이 돌아가요."""
import os, sys, json, re, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *

OLD = ["BodyAngleX", "BodyAngleY", "BrowInnerUp", "EyeSquintL", "EyeSquintR", "JawOpen", "MouthFunnel", "MouthPucker"]
FACE = ["FaceAngleX", "FaceAngleY", "FaceAngleZ", "MouthSmile", "MouthOpen", "Brows", "EyeOpenLeft", "EyeOpenRight"]
NEW = sorted(OLD + FACE)


def vb_frame(state, t):
    v = {n: abs(float(rng.normal(0, .03))) for n in OLD}
    v.update({n: float(x) for n, x in vts_frame(state, t).items() if n in FACE})
    if "talk" in state: v["JawOpen"] = v["MouthOpen"]
    if "xd" in state: v["JawOpen"] = .7; v["EyeSquintL"] = v["EyeSquintR"] = .6
    if "smile" in state: v["EyeSquintL"] = v["EyeSquintR"] = .3
    if "puff" in state: v["MouthPucker"] = v["MouthFunnel"] = .9; v["Brows"] = .9
    return v


PLAN = [("neutral", "n", 240), ("talking", "talk", 240), ("xd_face", "xd", 160), ("big_smile", "smile", 160),
        ("neutral", "n", 160), ("talking", "talk", 160), ("xd_face", "xd", 120), ("big_smile", "smile", 120)]


def write_stream(name, names):
    """2분 방송: 눈 감고 웃기(xd) 두 번"""
    d = core.STREAMS_DIR / name; (d / "thumbs").mkdir(parents=True, exist_ok=True)
    with open(d / "frames.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(core.STREAM_META + names)
        for i in range(3600):
            st = "xd" if i in range(900, 960) or i in range(2400, 2460) else ("talk" if (i // 240) % 2 else "n")
            v = vb_frame(st, i / 30)
            w.writerow([i, f"{i/30:.3f}", 1, 0] + [f"{v.get(n, .5):.4f}" for n in names])


def expect_error(fn, part):
    try:
        fn()
    except core.AppError as e:
        assert part in str(e), f"다른 오류: {e}"
        return
    raise SystemExit(f"오류가 나야 하는데 안 났어요: {part}")


cfg = {"input": {"source": "vbridger"}, "hotkeys": {"enabled": False}, "manual": {"enabled": False}, "setup_done": True,
       "vts": {"port": 8996},          # VTS 없음 (아무도 안 듣는 포트)
       "labels": [{"key": "0", "name": "neutral"}, {"key": "1", "name": "talking"},
                  {"key": "2", "name": "xd_face", "action": {"type": "expression", "file": "XD.exp3.json"}},
                  {"key": "3", "name": "big_smile", "action": {"type": "expression", "file": "Smile.exp3.json"}}]}
setup_app(Path(tempfile.gettempdir()) / "app_vbridger_old", cfg)
cfg = core.load_config()

# 값 이름만 있고 녹화는 한 줄도 없는 파일이면: 보관할 것도, 다시 녹화하라고 할 것도 없어요
write_samples(core.DATA_PATH, [], vb_frame, OLD)
core._recent.clear(); core.load_config()
assert not core.DATA_PATH.exists() and not core.old_samples_files() and not core.recent_log(5) and core.rerecord_reason() is None

# 0) 0.9.8에서 쓰던 상태 만들기: 커스텀 값만 있는 녹화·모델·방송 녹화
write_samples(core.DATA_PATH, PLAN, vb_frame, OLD)
core.train_model(cfg)
write_stream("20261210_210000", OLD)
before = core.DATA_PATH.read_bytes()

# 1) 녹화 파일을 다른 프로그램이 열고 있으면: 멈추지 않고 켜지고, 그대로 두었다가 다음에 다시 해요
rename = Path.rename
def locked(self, *a): raise PermissionError(13, "다른 프로세스가 파일을 사용 중")
Path.rename = locked
core._recent.clear(); core.load_config()
Path.rename = rename
assert core.DATA_PATH.read_bytes() == before and any("옮기지 못했어요" in l for l in core.recent_log(5))

# 2) 새 버전으로 켬: 예전 녹화는 내용 그대로 따로 두고, 모델은 건드리지 않아요
core._recent.clear()
cfg = core.load_config()
old = core.SRC_DIR / "samples_old.csv"
assert not core.DATA_PATH.exists() and old.read_bytes() == before, "지우지 않고 이름만 바꿔요"
assert core.sample_counts() == {} and core.MODEL_PATH.exists() and core.rerecord_reason() == "old"
assert any("다시 녹화해야 해요" in l and "samples_old.csv" in l for l in core.recent_log(5)), core.recent_log(5)
core._recent.clear(); core.load_config()
assert old.read_bytes() == before and not core.recent_log(5), "한 번만 해요"

# 3) 예전 모델로 계속 실행돼요
core.SOURCE_FACTORY = lambda c, n: FakeSource([("n", 1.0), ("xd", 1.5)], vb_frame, n)
sess = core.LiveSession(cfg, dry_run=True, hotkeys=False)
assert sess.names == OLD
seen = set()
while (s := sess.step()) is not None:
    seen |= set(s["active"])
sess.close(); core.SOURCE_FACTORY = None
assert "xd_face" in seen, seen

# 4) 화면: '녹화가 부족해요' 대신 왜 다시 녹화하는지 알려 줘요
from PySide6.QtWidgets import QApplication
import vts_auto_gui as G
app = QApplication(sys.argv)
w = G.MainWindow()
print("다음 할 일:", w.data_step[2])
assert w.data_step[0] == "record" and "VBridger" in w.data_step[2] and "다시 녹화" in w.data_step[2]
assert w.tabs.currentWidget() is w.tab_rec
w.vts_state = {"ok": True}; w._render_next()
assert "예전에 학습한 대로 실행할 수 있어요" in w.lbl_run_hint.text() and "준비가 안 됐어요" not in w.lbl_run_hint.text()
model = core.MODEL_PATH.read_bytes(); core.MODEL_PATH.unlink()      # 학습한 적이 없으면 실행할 수 없어요
w.refresh_all(); w._render_next()
assert "준비가 안 됐어요" in w.lbl_run_hint.text() and "다시 녹화" in w.lbl_run_hint.text()
core.MODEL_PATH.write_bytes(model)
w.close(); w.shutdown()

# 5) 다시 녹화하면 새 값까지 저장돼요. 아직 학습 전이면 후보 찾기는 학습부터 하라고 해요
expect_error(lambda: core.mine(cfg, open_browser=False), "녹화 데이터가 없어요")
write_samples(core.DATA_PATH, PLAN, vb_frame, NEW)
core.load_config()
assert core.samples_header_names() == NEW and not (core.SRC_DIR / "samples_old2.csv").exists(), "새 녹화는 그대로 둬요"
expect_error(lambda: core.mine(cfg, open_browser=False), "[학습]을 다시")
core.train_model(cfg)

# 6) 후보 찾기: 웃음·눈·고개 값이 없는 예전 방송과 다른 VBridger 설정으로 녹화한 방송은 빼고, 지금 설정의 방송만 봐요
MY = sorted(FACE + ["My" + n for n in OLD])
write_stream("20261226_200000", MY)
expect_error(lambda: core.mine(cfg, open_browser=False), "방송 녹화를 새로")
good = core.DATA_PATH.read_bytes()          # 새 설정으로 녹화만 하고 학습을 안 했으면, 방송을 새로 녹화할 게 아니라 학습부터 해야 해요
write_samples(core.DATA_PATH, PLAN[:2], vb_frame, MY)
expect_error(lambda: core.mine(cfg, open_browser=False), "[학습]을 다시")
core.DATA_PATH.write_bytes(good)
write_stream("20261226_210000", NEW)
core._recent.clear()
out = core.mine(cfg, open_browser=False)
assert any("2개는 빼고 찾아요: 20261210_210000, 20261226_200000" in l for l in core.recent_log(50))
data = json.loads(re.search(r"const DATA = (.*);\n", out.read_text(encoding="utf-8")).group(1).replace("<\\/", "</"))
eps = [e for s in data["label_sections"] for e in s["items"]]
print("후보:", [(e["session"], e["label"], e["start"], e["end"]) for e in eps])
assert data["sessions"] == ["20261226_210000"] and {e["session"] for e in eps} == {"20261226_210000"}
assert sum(e["label"] == "xd_face" for e in eps) == 2

# 7) 그런 방송에서 고른 검토 결과는 학습 데이터에 넣지 않아요 (없는 값이 0으로 들어가면 데이터가 망가져요)
n0 = core.sample_counts()
dec = [{"id": f"{s}:900-960:x", "session": s, "start": 900, "end": 960, "label": "xd_face"}
       for s in ("20261210_210000", "20261226_200000", "20261226_210000")]
review = core.SRC_DIR / "review.json"
def save_review(decisions): review.write_text(json.dumps({"version": 1, "review": "r", "decisions": decisions}), encoding="utf-8")
save_review(dec[:2])                        # 넣을 것이 하나도 없으면 '반영 완료'라고 하지 않아요
expect_error(lambda: core.apply_review(cfg, review), "학습 데이터에 넣지 않았어요")
assert core.sample_counts() == n0 and not core.load_applied()["ids"]
save_review(dec)
core._recent.clear()
counts, _ = core.apply_review(cfg, review)
assert counts == {"xd_face": 60} and core.sample_counts()["xd_face"] == n0["xd_face"] + 60, counts
assert [l.split()[-1] for l in core.recent_log(50) if "건너뜀" in l] == ["20261210_210000", "20261226_200000"]
assert core.load_applied()["ids"] == [dec[2]["id"]]

# 8) 예전 버전으로 돌아가 녹화한 뒤 다시 올려도 앞의 것을 덮어쓰지 않아요
core.DATA_PATH.unlink()
write_samples(core.DATA_PATH, PLAN[:2], vb_frame, OLD)
core.load_config()
assert old.read_bytes() == before and (core.SRC_DIR / "samples_old2.csv").exists() and len(core.old_samples_files()) == 2

# 9) 다른 입력의 녹화는 건드리지 않아요 (웹캠 녹화에는 원래 VTS 이름이 없어요)
core.use_source("webcam")
write_samples(core.DATA_PATH, [("neutral", "n", 10)], bs_frame, N)
core.use_source("webcam")
assert core.sample_counts() == {"neutral": 10} and not core.old_samples_files()
print("VBRIDGER OLD OK")
