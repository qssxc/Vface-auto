"""VBridger 설정을 바꿨을 때: 맞지 않는 녹화는 지우지 않고 따로 두고 바로 새로 녹화해요. 설정을 되돌리면 예전 녹화를 다시 써요.
· VBridger가 다시 연결하는 잠깐을 '바뀜'으로 보지 않기 · VBridger가 없으면 녹화를 건드리지 않기 · 켜 둔 사이에 바뀐 경우 · 화면 안내"""
import os, sys, math, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS, DEFAULT_INPUTS
import vface.inputs.vbridger as vb

vb.SETTLE_SEC, vb.RECONNECT_SEC = 1.6, 1.8       # 테스트를 빨리 끝내려고 줄여요 (VBridger가 다시 연결하는 1초보다는 길게)
FACE = sorted(n for n in DEFAULT_INPUTS if not n.startswith(("Voice", "Hand", "BothHands", "Mouse", "FacePosition")))
SETS = {"A": ["BodyAngleX", "BodyAngleY", "BodyAngleZ", "BrowInnerUp", "EyeSquintL", "EyeSquintR", "JawOpen", "MouthFunnel",
              "MouthPucker", "MouthShrug"],
        "B": ["BodyAngleX", "BodyAngleY", "BodyAngleZ", "TongueCurl", "CheekL", "CheekR", "JawLeft", "JawRight", "LipUp", "LipDown"]}
NAMES = {k: sorted(FACE + v) for k, v in SETS.items()}
STATE = {"set": "A", "vb": True, "gone_at": 0.0, "off": False}
GAP, ADD = 0.9, 0.03       # 실제 VBridger: 연결할 때 값을 모두 지우고 0.9초 뒤 하나씩 다시 만들어요


def value(n, t):
    return .5 + .3 * math.sin(t * 7 + len(n))


def inputs():
    t = time.monotonic()
    return {n: value(n, t) if n in FACE else 0.0 for n in DEFAULT_INPUTS}


def custom():
    t = time.monotonic()
    out = [{"name": "HeartRate", "addedBy": "vts-heartrate", "value": 72, "min": 0, "max": 200}]
    if STATE["vb"]:
        n = int(max(0.0, t - STATE["gone_at"] - GAP) / ADD)
        out += [{"name": k, "addedBy": "VBridger", "value": 0.0 if STATE["off"] else value(k, t), "min": 0, "max": 1}
                for k in SETS[STATE["set"]][:n]]             # off: VBridger를 꺼서 이름만 남고 값은 기본값(0)
    return out


def switch(to):
    """VBridger에서 다른 설정을 불러와 다시 연결"""
    STATE.update(set=to, gone_at=time.monotonic())


def expect_error(fn, *parts):
    try:
        s = fn()
    except core.AppError as e:
        assert all(p in str(e) for p in parts), f"다른 오류: {e}"
        return e
    s.close()
    raise SystemExit(f"오류가 나야 하는데 안 났어요: {parts}")


def files():
    return {p.name: p.read_bytes() for p in core.SRC_DIR.glob("samples*.csv")}


cfg = {"input": {"source": "vbridger", "vts_fps": 50}, "hotkeys": {"enabled": False}, "manual": {"enabled": False}, "setup_done": True,
       "labels": [{"key": "0", "name": "neutral"}, {"key": "1", "name": "talking"},
                  {"key": "2", "name": "big_smile", "action": {"type": "expression", "file": "Smile.exp3.json"}}]}
setup_app(Path(tempfile.gettempdir()) / "app_vbridger_change", cfg)
cfg = core.load_config()
vts = MockVTS(port=8001)
vts.expr = {"Smile.exp3.json": False}; vts.face_found = False
vts.inputs, vts.custom = inputs, custom

LEVEL = {"n": .2, "talk": .5, "smile": .8}
PLAN = [("neutral", "n", 230), ("talking", "talk", 230), ("big_smile", "smile", 160)] * 2     # 마법사 기준으로 모두 '완료'
maker = lambda st, t: {n: LEVEL[st] + float(rng.normal(0, .03)) for n in NAMES["A"] + NAMES["B"]}
write_samples(core.DATA_PATH, PLAN, maker, NAMES["A"])
core.train_model(cfg)
A, model = core.DATA_PATH.read_bytes(), core.MODEL_PATH.read_bytes()

# 1) VBridger가 다시 연결하는 중에 켜도 (값이 0.9초 동안 모두 없다가 하나씩 생겨요) 녹화를 건드리지 않아요
switch("A")
s = core.RecordSession(cfg)
assert s.names == NAMES["A"] and not s.notice and s.counts["neutral"] == 460; s.close()
assert files() == {"samples.csv": A}
switch("A")
src = core.open_source(cfg)                      # 새로 녹화할 때 만들다 만 목록으로 시작하지 않아요
assert src.names == NAMES["A"], src.names; src.close()

# 2) 설정을 바꾸면: 실행과 방송 녹화는 왜 안 되는지, 어떻게 하면 되는지 알려 주고 녹화는 그대로 둬요
switch("B")
for S in (core.LiveSession, core.StreamSession):
    e = expect_error(lambda: S(cfg, hotkeys=False), "VBridger 설정", "[② 녹화·학습]", "다시 녹화하고 학습", "없는 값 7/10개")
    assert isinstance(e, core.NamesChanged)
print("실행하면 →", str(e).splitlines()[0])
assert files() == {"samples.csv": A}

# 3) 녹화 입력을 켜면 바로 새로 녹화할 수 있어요. 예전 녹화는 내용 그대로 따로 두고, 모델은 건드리지 않아요
core._recent.clear()
s = core.RecordSession(cfg)
assert s.names == NAMES["B"] and not any(s.counts.values()) and "다시 녹화해야 해요" in s.step()["notice"]
s.close()
print([l for l in core.recent_log(10) if "따로 뒀어요" in l][0])
assert files()["samples_old.csv"] == A and core.samples_header_names() == NAMES["B"]
assert core.MODEL_PATH.read_bytes() == model and core.rerecord_reason() == "changed"

# 4) 아무것도 녹화하지 않고 설정을 되돌리면: 방송 녹화도 바로 되고, 예전 녹화가 그대로 돌아와요
switch("A")
s = core.StreamSession(cfg, hotkeys=False)
assert s.src.names == NAMES["A"], "한 줄도 없는 녹화 파일의 값 이름에 매이지 않아요"; s.close()
s = core.RecordSession(cfg)
assert s.names == NAMES["A"] and s.counts["big_smile"] == 320 and "다시 불러왔어요" in s.notice; s.close()
assert files() == {"samples.csv": A} and core.rerecord_reason() is None

# 5) 두 설정을 오가도 각자의 녹화를 써요 (어느 쪽도 잃어버리지 않아요)
def record(sess, label, n):
    sess.start(label); rows = 0
    while rows < n:
        rows += bool(sess.step()["face"])
    sess.stop(); sess.step()

switch("B")
s = core.RecordSession(cfg); record(s, "neutral", 40); s.close()
B = core.DATA_PATH.read_bytes()
assert core.sample_counts() == {"neutral": 40}
switch("A"); core.RecordSession(cfg).close()
assert files() == {"samples.csv": A, "samples_old2.csv": B}, sorted(files())
switch("B"); core.RecordSession(cfg).close()
assert files() == {"samples.csv": B, "samples_old.csv": A}, sorted(files())

# 6) VBridger가 없으면 (다른 플러그인 값만 보임) 설정이 바뀐 것으로 보지 않아요
STATE["vb"] = False
expect_error(lambda: core.RecordSession(cfg), "찾지 못했어요", "Start Sending")
assert files() == {"samples.csv": B, "samples_old.csv": A}
STATE["vb"] = True

# 7) 파일을 다른 프로그램이 열고 있으면 옮기지 않고 알려 줘요
switch("A")
rename = Path.rename
def locked(self, *a): raise PermissionError(13, "다른 프로세스가 파일을 사용 중이기 때문에 프로세스가 액세스 할 수 없습니다")
Path.rename = locked
e = expect_error(lambda: core.RecordSession(cfg), "옮기지 못했어요", "닫고 다시")
Path.rename = rename
from gui_common import friendly_error
assert friendly_error(str(e))[0].startswith("녹화 파일(samples.csv)"), "다른 안내로 바뀌지 않아요"
assert files() == {"samples.csv": B, "samples_old.csv": A}

# 8) 녹화 입력을 켜 둔 사이에 바뀌면: 잠깐 다시 연결하는 건 기다리고, 정말 바뀌었으면 입력을 꺼요. 그동안은 한 줄도 저장하지 않아요
def run(sess, sec):
    out, end = [], time.monotonic() + sec
    while time.monotonic() < end:
        out.append(sess.step())
        if out[-1] is None:
            break
    return out

switch("B"); time.sleep(GAP + .5)
s = core.RecordSession(cfg); record(s, "talking", 20); s.start("talking")
n0 = s.step()["counts"]["talking"]
switch("B")                                      # 같은 설정으로 다시 연결
out = run(s, GAP + .6)
assert out[-1] is not None and not out[5]["face"] and out[-1]["face"], "다시 연결하면 이어서 녹화해요"
n1 = out[-1]["counts"]["talking"]; assert n1 > n0
switch("A")
n1 = max(n1, s.step()["counts"]["talking"])
out = run(s, 5)
assert out[-1] is None, "설정이 바뀌었는데 입력이 안 꺼져요"
assert out[-2]["counts"]["talking"] == n1, "바뀐 뒤에는 저장하지 않아요"
s.close()
core.RecordSession(cfg).close()                  # 다시 켜면 바로 이어져요
assert files()["samples.csv"] == A and len(files()) == 2

# 9) 실행 중에 바뀌면: 엉뚱한 표정을 켜지 않게 '얼굴 없음'으로 기다리고, 되돌리면 이어서 동작해요
core._recent.clear()
s = core.LiveSession(cfg, dry_run=True, hotkeys=False)
assert run(s, .5)[-1]["face"]
switch("B"); s.step()
out = run(s, 3.0)
assert out[-1] is not None and not any(x["face"] for x in out[2:])
assert len([l for l in core.recent_log(50) if "설정이 바뀌어서 표정을 읽을 수 없어요" in l]) == 1
assert not [l for l in core.recent_log(50) if "그대로예요" in l]
switch("A")
assert run(s, GAP + .8)[-1]["face"]; s.close()

# 10) 화면: 녹화를 켜면 목록을 다시 세고 까닭을 보여 줘요. '다음 할 일'도 같이 바뀌어요
from PySide6.QtWidgets import QApplication, QMessageBox
import vts_auto_gui as G
app = QApplication(sys.argv)
BOX = []
QMessageBox.warning = staticmethod(lambda *a, **k: BOX.append(a[2]))
for p in core.old_samples_files(): p.unlink()      # B 설정으로는 녹화한 적이 없는 상태로
w = G.MainWindow(); w.resize(1180, 800); w.show()
def pump(until, sec=8):
    end = time.monotonic() + sec
    while time.monotonic() < end and not until():
        app.processEvents(); time.sleep(.005)
    assert until(), "기다려도 안 바뀌어요"
page = w.rec_page
marks = lambda: [page.lst.item(i).text().split()[-1] for i in range(page.lst.count())]
assert w.data_step[0] == "run", w.data_step
w.tabs.setCurrentWidget(w.tab_rec); w.rec_seg.set_current(0)
switch("B")
w.toggle_rec_page()
assert marks() == ["완료"] * 3
pump(lambda: page.ready)
print("녹화 화면:", marks(), "·", page.lbl_inst.text()[:90])
assert marks() == ["○"] * 3 and page.cur == 0 and "VBridger 설정이 바뀌어서" in page.lbl_inst.text()
assert "VBridger 설정이 바뀌었어요" in w.data_step[2] and w.data_step[0] == "record"
w.vts_state = {"ok": True}; w._render_next()
assert "준비가 안 됐어요" in w.lbl_run_hint.text() and "VBridger 설정이 바뀌었어요" in w.lbl_run_hint.text()
if len(sys.argv) > 1:
    app.processEvents(); w.grab().save(sys.argv[1])
w.toggle_rec_page()
switch("A")
w.toggle_rec_page(); page.lst.setCurrentRow(2)   # [이 표정 더 녹화]처럼 표정을 골라 두고 켠 경우
pump(lambda: page.ready)
assert marks() == ["완료"] * 3 and "다시 불러왔어요" in page.lbl_inst.text() and w.data_step[0] == "run", w.data_step
assert page.cur == page.lst.currentRow() == 2
STATE["off"] = vts.face_found = True             # VBridger는 꺼졌는데 캐릭터는 VTS 카메라로 움직이는 중: 까닭과 할 일을 보여 줘요
pump(lambda: page.face.text())
print("녹화 화면:", page.face.text())
assert all(x in page.face.text() for x in ("VBridger에서 값이 안 와요", "VTS 자체 트래킹", "Start Sending", "녹화되지 않아요"))
s = core.LiveSession(cfg, dry_run=True, hotkeys=False)
w.on_live(s.step()); s.close()
assert "얼굴 없음 (VBridger에서 값이 안 와요)" in w.run_sub.text(), w.run_sub.text()
STATE["off"] = vts.face_found = False
pump(lambda: not page.face.text())
w.toggle_rec_page()
STATE["vb"] = False                              # VBridger 값이 없을 때: 녹화는 그대로 두고, 무엇을 하면 되는지만 보여 줘요
w.toggle_rec_page(); pump(lambda: BOX and not w.rec_running())
assert "Start Sending" in BOX[0] and "입력 방식(설정)" not in BOX[0], BOX
assert marks() == ["완료"] * 3 and w.data_step[0] == "run"
# 다른 설정의 녹화가 돌아왔는데 모델은 예전 것이면 (파일 날짜는 모델보다 옛날이어도) 다시 학습하라고 해요
core.put_samples_aside()
write_samples(core.DATA_PATH, PLAN, maker, NAMES["B"])
os.utime(core.DATA_PATH, (1, 1))
w.refresh_all()
assert w.data_step[0] == "train", w.data_step
w.close(); w.shutdown()

# 11) 표정 이름을 바꾸면 따로 둔 녹화의 이름도 같이 바뀌어요 (설정을 되돌렸을 때 그 표정만 다시 녹화하게 되지 않게)
before = files()
core.rename_samples({"big_smile": "grin", "neutral": "calm"})
assert len(before) == 2 and files() == {k: v.replace(b"neutral", b"calm").replace(b"big_smile", b"grin") for k, v in before.items()}
print("VBRIDGER CHANGE OK")
