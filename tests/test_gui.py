import os, sys, json, time, threading
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer
import vts_auto_gui as G
G.MainWindow.error = lambda self, msg, title='오류': print('[알림창]', title, str(msg)[:200])
from PySide6.QtWidgets import QMessageBox as _QMB
_QMB.information = staticmethod(lambda *a, **k: None)
_QMB.question = staticmethod(lambda *a, **k: _QMB.No)

# 앞 테스트에서 만든 웹캠 앱(학습 완료)을 그대로 사용
core.CONFIG_PATH = Path("/tmp/app_webcam/config.json"); core.DATA_ROOT = Path("/tmp/app_webcam/data")
core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
cfg = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8")); cfg["manual"]["hold_sec"] = 6; cfg["hotkeys"] = core.DEFAULT_CONFIG["hotkeys"] | {"enabled": False}; cfg["setup_done"] = True
core.CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
# 방송 녹화 하나 만들어 두기 (방송 후보 탭 목록용)
core.load_config()
SCHED = [("n", 2), ("smile", 4), ("n", 2), ("smile", 8), ("n", 30)]
core.SOURCE_FACTORY = lambda c, names: FakeSource(SCHED, bs_frame, names)
vts = MockVTS()
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False}
vts.hotkeys = [{"name": "XDKey", "hotkeyID": "hkXD", "type": "ToggleExpression", "file": "XD.exp3.json"},
               {"name": "PoutKey", "hotkeyID": "hkPO", "type": "ToggleExpression", "file": "Pout.exp3.json"}]
QMessageBox.warning = staticmethod(lambda *a, **k: print("[알림창]", a[2][:200]))

app = QApplication(sys.argv)
w = G.MainWindow(); w.resize(1280, 860); w.show()
shots = []
def shot(name):
    p = f"/tmp/gui_{name}.png"; w.grab().save(p); shots.append(p); print("screenshot", p)
steps = []
def at(sec, fn): steps.append((sec, fn))
def wait_until(t):
    end = time.monotonic() + t
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.01)

# 1) 실행 탭: 시작 → 웃음 → 사용자 수동 조작
w.tabs.setCurrentWidget(w.tab_run)
w.chk_log.setChecked(True)
w.toggle_run()
wait_until(4.0); shot("run_active")
vts.user_hotkey("XDKey"); wait_until(2.0); shot("run_manual")
w.toggle_run(); wait_until(1.5)
# 2) 녹화 탭 (안내 녹화)
w.tabs.setCurrentWidget(w.tab_rec); wait_until(0.3)
w.toggle_rec_page(); wait_until(1.0)
rp = w.rec_page
while not rp.ready: wait_until(0.1)
rp.lst.setCurrentRow([s[0] for s in rp.steps].index("big_smile")); wait_until(0.1)
rp.start_rec(); wait_until(4.5); shot("record")
while rp.recording or rp.count_left: wait_until(0.1)
w.toggle_rec_page(); wait_until(1.0)
print("녹화 탭 big_smile:", core.sample_counts().get("big_smile"))
# 3) 학습 탭
w.train(); wait_until(0.5)
while w.task: wait_until(0.2)
wait_until(0.5); shot("train")
# 4) 방송 후보 탭
w.tabs.setCurrentWidget(w.tab_mine); wait_until(0.5); shot("mine")
# 5) 설정 탭
w.tabs.setCurrentWidget(w.tab_settings); wait_until(0.5); shot("settings")
# 민감도 슬라이더 → 숫자, 키 눌러서 단축키 등록
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
w.sld_sens.setValue(3); w.sld_sens.sliderReleased.emit(); wait_until(0.1)
print("민감도 3 →", w.dsp_on.value(), w.dsp_off.value(), w.spn_hold.value(), "|", w.lbl_sens.text())
ed = w.txt_hk["pause"]; ed.setFocus(); wait_until(0.1)
QTest.keyClick(ed, Qt.Key_F9, Qt.ControlModifier | Qt.ShiftModifier); wait_until(0.1)
QTest.keyClick(w.txt_hk["mark"], Qt.Key_M)  # 조합키 없이 글자만 → 거부돼야 함
w.txt_hk["mark"].setFocus(); QTest.keyClick(w.txt_hk["mark"], Qt.Key_M); wait_until(0.1)
print("일시정지 단축키:", ed.combo, "| 표시(글자만 눌렀을 때):", w.txt_hk["mark"].text()[:30])
w.btn_adv.setChecked(True); wait_until(0.3); shot("settings_adv")
w.save_settings(); wait_until(0.3)
c2 = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
print("저장됨:", c2["detection"]["on_threshold"], c2["detection"]["hold_frames"], c2["hotkeys"]["pause"])
print("세션 목록:", [w.lst_sessions.item(i).text() for i in range(w.lst_sessions.count())])
w.close()
