"""마법사: VBridger가 연결돼 있으면 연결 화면에 표시하고 입력 방식을 VBridger로 골라 둬요. 꺼져 있으면 골라 두지 않아요"""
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
# 실제처럼: 웃음·눈·고개는 VTS 기본 입력으로, 나머지만 VBridger 커스텀 입력으로 들어와요
vts.inputs = lambda: {n: float(np.random.rand()) for n in ("MouthSmile", "EyeOpenLeft", "FaceAngleX", "VoiceVolume", "MousePositionX")}
vts.custom = lambda: [{"name": n, "addedBy": "VBridger", "value": float(np.random.rand()), "min": 0, "max": 1}
                      for n in ("JawOpen", "MouthPucker")]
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
assert "VBridger" in cp.status.text() and "받는 값 5개" in cp.status.text(), cp.status.text()   # 얼굴 값 3 + 커스텀 2
wz.grab().save("/tmp/wizvb_2_connect.png")
wz.next(); pump(0.2)
ip = wz.pages[2]
assert ip.r_vb.isChecked(), "VBridger 자동 선택"
wz.grab().save("/tmp/wizvb_3_input.png")
assert ip.on_next() and wz.cfg["input"]["source"] == "vbridger" and core.SOURCE == "vbridger"

# 표정·움직임 탭의 '얼굴 값' 목록에도 웃음·눈이 나와요 (마이크·마우스 값은 안 나와요)
from editor import ExpressionEditor
assert sorted(ExpressionEditor._input_names(wz.vts_info)) == ["EyeOpenLeft", "FaceAngleX", "JawOpen", "MouthPucker", "MouthSmile"]

# VBridger를 꺼도 만든 값의 이름은 VTS에 남고 값만 기본값(0)이에요. 예전에 한 번 써 본 사람에게 '연결됨'이라고 하거나 VBridger를 골라 두면 안 돼요
sent = vts.custom
vts.custom = lambda: [dict(p, value=0.0) for p in sent()]
def look(found):
    """새 마법사에서 연결 화면과 입력 방식 화면까지"""
    vts.face_found = found
    w2 = W.SetupWizard(None, dict(cfg, input={"source": "vts"})); w2.show(); pump(0.1); w2.next(); pump(0.1)
    c = w2.pages[1]; c.connect()
    while c.task.isRunning(): pump(0.05)
    pump(0.1); w2.next(); pump(0.1)
    return c.status.text(), w2.pages[2], w2
txt, ip2, w2 = look(True)                       # VTS 자체 카메라로 캐릭터를 움직이는 중
assert "값이 안 와요" in txt and "인식 중" in txt and "받는 값" not in txt, txt
assert ip2.r_vts.isChecked() and "Start Sending" in ip2.warn.text(), ip2.warn.text()
assert ip2.on_next() and w2.cfg["input"]["source"] == "vts" and not WARN
w2.close()
txt, ip2, w2 = look(False)                      # 둘 다 꺼져 있으면 쓰는 쪽을 켜라고 해요
assert "값이 안 와요" in txt and "VTS 트래킹을 쓴다면" in txt and "Start Sending" in txt, txt
w2.close(); vts.face_found = False

# VBridger가 만든 값이 없는데 VBridger를 고르면 막고 안내 (VTS 기본 값은 VBridger가 없어도 있어요)
vts.custom = lambda: []
wz.vts_info = core.check_vts(cfg)
assert wz.vts_info["inputs"] and not wz.vts_info["vbridger_found"]
ip.r_vb.setChecked(True)
assert ip.on_next() is False and WARN == ["VBridger 값이 없어요"]
print("WIZARD VBRIDGER OK")
