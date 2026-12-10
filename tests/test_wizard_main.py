"""메인 창: 첫 실행이면 마법사 자동 열기 → '테스트 해보기'로 끝내면 실행 탭에서 테스트 시작"""
import os, sys, json, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.warning = staticmethod(lambda *a, **k: print("[경고창]", a[2][:200]))
import wizard as W, vts_auto_gui as G

core.CONFIG_PATH = Path("/tmp/app_wizard/config.json"); core.DATA_ROOT = Path("/tmp/app_wizard/data"); core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8")); c["setup_done"] = False; import shutil; M = core.DATA_ROOT / "vts" / "model.joblib"; shutil.move(str(M), "/tmp/model_backup.joblib"); c["hotkeys"]["enabled"] = False
core.CONFIG_PATH.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
vts = MockVTS(port=8001)
vts.expr = {f: False for f in ["XD.exp3.json", "Pout.exp3.json", "TailWag.exp3.json", "Tilt.exp3.json"]}
vts.inputs = lambda: vts_frame("smile", time.monotonic())
opened = []
def fake_exec(self):
    opened.append(True); shutil.move("/tmp/model_backup.joblib", str(M)); self.finish("test"); return 1  # 마법사에서 학습한 셈
W.SetupWizard.exec = fake_exec
app = QApplication(sys.argv)
w = G.MainWindow(); w.show()
end = time.monotonic() + 6
while time.monotonic() < end: app.processEvents(); time.sleep(0.01)
print("마법사 자동으로 열림:", bool(opened))
print("실행 중:", bool(w.worker and w.worker.isRunning()), "| VTS 제어 없이 테스트:", w.chk_dry.isChecked(), "| 상태:", w.run_status.text())
print("setup_done 저장:", json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["setup_done"])
w.grab().save("/tmp/main_after_wizard.png")
w.close()
