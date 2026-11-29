"""마법사: VBridger가 연결돼 있으면 연결 화면에 표시하고 입력 방식을 VBridger로 골라 둬요"""
import os, sys, json, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
import wizard as W

cfg = json.load(open(Path(__file__).resolve().parents[1] / "config.json"))
cfg["input"] = {"source": "vts"}
setup_app("/tmp/app_wizard_vb", cfg)
cfg = core.load_config()
vts = MockVTS(port=8001)
vts.expr = {"XD.exp3.json": False}
vts.face_found = False
vts.inputs = lambda: {"MouthSmile": 0.0}
VB = {"on": True}
vts.custom = lambda: [{"name": n, "addedBy": "VBridger", "value": float(np.random.rand()), "min": 0, "max": 1}
                      for n in ("EyeOpenLeft", "MouthSmile", "JawOpen")] if VB["on"] else []
app = QApplication(sys.argv)
WARN = []
QMessageBox.warning = staticmethod(lambda *a, **k: WARN.append(a[1]))
def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.005)

wz = W.SetupWizard(None, cfg); wz.show(); pump(0.2); wz.next(); pump(0.2)
cp = wz.pages[1]; cp.connect()
while cp.task.isRunning(): pump(0.1)
pump(0.3)
assert "VBridger" in cp.status.text() and "3개" in cp.status.text(), cp.status.text()
wz.grab().save("/tmp/wizvb_2_connect.png")
wz.next(); pump(0.2)
ip = wz.pages[2]
assert ip.r_vb.isChecked(), "VBridger 자동 선택"
wz.grab().save("/tmp/wizvb_3_input.png")
assert ip.on_next() and wz.cfg["input"]["source"] == "vbridger" and core.SOURCE == "vbridger"

# VBridger 값이 없는데 VBridger를 고르면 막고 안내
wz.vts_info = dict(wz.vts_info, vbridger_inputs=[], vbridger_found=False)
ip.r_vb.setChecked(True)
assert ip.on_next() is False and WARN == ["VBridger 값이 없어요"]
print("WIZARD VBRIDGER OK")
