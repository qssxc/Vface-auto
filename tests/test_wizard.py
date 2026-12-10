"""첫 실행 마법사 전체 흐름 (가짜 VTS, VTS 트래킹 입력)"""
import os, sys, json, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
import wizard as W

cfg = json.load(open(Path(__file__).resolve().parents[1] / "config.json"))
cfg["input"]["vts_fps"] = 50
setup_app("/tmp/app_wizard", cfg)
cfg = core.load_config()
vts = MockVTS(port=8001)
vts.expr = {f: False for f in ["XD.exp3.json", "Pout.exp3.json", "TailWag.exp3.json", "Tilt.exp3.json"]}
STATE_OF = {"neutral": "n", "talking": "talk", "xd_face": "xd", "big_smile": "smile", "갸웃": "tilt", "sad": "sad"}
app = QApplication(sys.argv)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: (print("[경고창]", a[2][:300]), sys.exit(1)))
wz = W.SetupWizard(None, cfg); wz.show()
rp = next(p for p in wz.pages if isinstance(p, W.RecordPage))
def cur_state():
    if rp.recording and rp.steps:
        return STATE_OF.get(rp.steps[rp.cur][0], "n")
    return "n"
vts.inputs = lambda: vts_frame(cur_state(), time.monotonic())
def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.005)
def shot(name):
    p = f"/tmp/wiz_{name}.png"; wz.grab().save(p); print("screenshot", p)

pump(0.3); shot("1_welcome"); wz.next(); pump(0.2)
cp = wz.pages[1]; assert not wz.b_next.isEnabled()
cp.connect()
while cp.task.isRunning(): pump(0.1)
pump(0.3); shot("2_connect"); wz.next(); pump(0.2)
assert wz.pages[2].r_vts.isChecked(), "VTS가 기본 선택이어야 해요"
shot("3_input"); wz.next(); pump(0.3)
ep = wz.pages[3]
for f, use, name, talk in ep.rows:
    if f == "Pout.exp3.json": use.setChecked(False)
    if f == "TailWag.exp3.json": use.setChecked(True); talk.setChecked(True)
    if f == "Tilt.exp3.json": use.setChecked(True); name.setText("갸웃")
pump(0.2); shot("4_expressions"); wz.next(); pump(0.5)
print("녹화 단계:", [s[0] for s in rp.steps])
while not rp.ready: pump(0.1)
shot_taken = False
redo_done = False
while not rp.can_next():
    name = rp.steps[rp.cur][0]
    rp.start_rec()
    while rp.count_left or rp.recording:
        pump(0.05)
        if not shot_taken and rp.recording and name == "talking" and rp.bar.value() > 150:
            shot("5_record"); shot_taken = True
    pump(1.1)
    if name == "neutral" and not redo_done:     # '다시 녹화' 한 번 시험
        rp.lst.setCurrentRow(0); pump(0.1); rp.redo(); pump(0.4); redo_done = True
        print("다시 녹화 후 neutral:", rp.counts.get("neutral", 0))
        rp.lst.setCurrentRow(0); pump(0.1)
print("녹화 결과:", {k: v for k, v in rp.counts.items()})
shot("5b_record_done")
wz.next(); tp = wz.pages[5]
while not tp.ok: pump(0.2)
pump(0.3); shot("6_train"); wz.next(); pump(0.3); shot("7_done")
wz.finish("test")
c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
print("저장된 레이블:", [(l["key"], l["name"], (l.get("action") or {}).get("file"), l.get("allow_talking", False)) for l in c["labels"]])
print("setup_done:", c["setup_done"], "| 입력:", c["input"]["source"], "| 모델:", core.MODEL_PATH.exists())
