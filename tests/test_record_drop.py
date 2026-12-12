"""녹화 중에 입력이 끊겨도 녹화 화면이 '녹화 중'에서 멈추지 않는지, 입력을 다시 켜면 이어서 녹화할 수 있는지"""
import os, sys, json
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox
import wizard as W

app = QApplication(sys.argv)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.warning = staticmethod(lambda *a, **k: None)

c = json.loads(json.dumps(core.DEFAULT_CONFIG)); c["hotkeys"]["enabled"] = False
setup_app(Path(tempfile.gettempdir()) / "app_record_drop", c)
cfg = core.load_config()
NAMES = ["ValueA", "ValueB"]
seconds = {"n": 4.5}            # 첫 입력: 3초 카운트다운 뒤 약 1.5초 녹화하다가 끊겨요
core.SOURCE_FACTORY = lambda cfg, names: FakeSource([("n", seconds["n"])], lambda st, t: [0.1, 0.2], names or NAMES)

shim = type("Shim", (), {})(); shim.cfg = cfg; shim.update_nav = lambda: None
rp = W.RecordPage(shim)

def pump(sec, until=None):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.005)
        if until and until():
            return True
    return bool(until and until())

rp.enter()
assert pump(5, lambda: rp.ready), "입력이 켜지지 않았어요"
rp.start_rec()
assert pump(5, lambda: rp.recording), "녹화가 시작되지 않았어요"
assert pump(6, lambda: not rp.worker or not rp.worker.isRunning()), "가짜 입력이 끝나지 않았어요"
pump(0.3)
print("입력이 끊긴 뒤: recording =", rp.recording, "| 목록 사용 가능 =", rp.lst.isEnabled(), "| 카운트다운 =", rp.count_left)
assert not rp.recording, "입력이 끊겼는데 '녹화 중'으로 남아 있어요"
assert rp.lst.isEnabled(), "입력이 끊겼는데 표정 목록이 잠겨 있어요"
assert not rp.btn_start.isEnabled(), "입력이 없는데 [녹화 시작]이 눌려요"
before = rp.counts.get("neutral", 0)

# 입력을 다시 켜면 이어서 녹화할 수 있어요
seconds["n"] = 30
rp.enter()
assert pump(5, lambda: rp.ready and rp.btn_start.isEnabled()), "다시 켠 입력으로 녹화를 시작할 수 없어요"
rp.start_rec()
assert pump(5, lambda: rp.recording), "다시 켠 뒤 녹화가 시작되지 않았어요"
assert pump(4, lambda: rp.counts.get("neutral", 0) > before + 30), "다시 켠 뒤 녹화 개수가 늘지 않아요"
print("다시 켠 뒤 녹화 개수:", before, "→", rp.counts.get("neutral", 0))
rp.leave()
assert not rp.recording and rp.lst.isEnabled(), "입력을 끈 뒤에도 녹화 상태가 남아 있어요"
print("OK")
