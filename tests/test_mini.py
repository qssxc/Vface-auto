"""방송용 작은 창·트레이: 기본은 꺼짐, 켜면 실행 상태를 따라가고 버튼이 메인 창을 움직이는지"""
import os, sys, json, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
import vts_auto_gui as G
import gui_mini
import numpy as np
alerts = []
G.MainWindow.error = lambda self, msg, title="오류": alerts.append((title, msg))

tmp = Path(tempfile.gettempdir()) / "app_mini"
cfg = json.loads(json.dumps(core.DEFAULT_CONFIG)); cfg["setup_done"] = True; cfg["hotkeys"]["enabled"] = False
cfg["vts"]["port"] = 8995
cfg.pop("ui")                       # 예전 config (ui 없음)
setup_app(tmp, cfg)
core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
core.load_config()

app = QApplication(sys.argv)
fails = []
def check(ok, msg):
    print(("OK  " if ok else "FAIL") + "  " + msg)
    if not ok: fails.append(msg)
def pump(t=0.2):
    e = time.monotonic() + t
    while time.monotonic() < e: app.processEvents(); time.sleep(0.01)
def saved():
    return json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))

# 1) 기본은 꺼짐
c = core.load_config()
check(c["ui"]["mini_window"] is False and c["ui"]["tray"] is False, "예전 config → 작은 창·트레이 기본 꺼짐")
w = G.MainWindow(); w.show()
try:
    w.watcher.status.disconnect()
except Exception:
    pass
pump()
check(not w.chk_mini.isChecked() and not w.chk_tray.isChecked(), "설정 탭 체크도 꺼짐")
check(w.mini is None and w.tray is None, "꺼져 있으면 작은 창·트레이를 만들지 않음")

# 실제 실행 대신 가짜 작업 (모델 없이 시작 흐름만)
class FakeWorker:
    kind = "live"
    def __init__(self): self.cmds = []
    def isRunning(self): return True
    def command(self, a): self.cmds.append(a)
    def stop(self): pass
    def wait(self, *_): return True
started = []
def fake_start(factory, kind, on_snap):
    w.worker = FakeWorker(); started.append(kind)
w._start_worker = fake_start
w.busy = lambda: False

w.toggle_run(); pump()
check(started == ["live"] and w.mini is None, "꺼져 있으면 실행해도 작은 창이 안 뜸")
w.worker = None; w._worker_finished(); pump()

# 2) 작은 창 켜기 → 바로 저장, 실행하면 뜸
w.chk_mini.setChecked(True); pump(0.9)
check(saved()["ui"]["mini_window"] is True, "작은 창 켜면 바로 저장")
check(w.mini is not None and not w.mini.isVisible(), "켜도 실행 전에는 안 뜸")
w.toggle_run(); pump()
m = w.mini
check(m.isVisible() and bool(m.windowFlags() & G.Qt.WindowStaysOnTopHint), "실행하면 작은 창이 항상 위로 뜸")
check(m.btn_run.text() == "■ 정지" and m.btn_pause.isEnabled(), "작은 창: 실행 중 → [■ 정지], 일시정지 켜짐")
snap = {"blocked": {}, "paused": False, "triggers_on": True, "active": ["smile"], "fps": 30.0, "logging": True,
        "marks": 2, "face": True, "image": np.zeros((120, 160, 3), np.uint8), "groups": {"face": ["smile"]}, "trigger_probs": {"smile": 0.9},
        "probs": {"smile": 0.9}, "on_threshold": 0.75, "values": {}, "pranges": {}}
w.on_live(snap); pump()
check("smile" in m.lbl_status.text() and "방송 녹화 중" in m.lbl_sub.text(), "작은 창이 실행 상태를 따라감")
w.on_live(dict(snap, face=False, why="VBridger에서 값이 안 와요. VBridger 화면의 얼굴이 움직이는지 봐 주세요.")); pump()
check("얼굴 없음 (VBridger에서 값이 안 와요)" in m.lbl_sub.text(), "얼굴 없음의 까닭은 첫 문장만 보임")
w.on_live(dict(snap, face=False, why=" ".join(["VBridger 값이 1초 넘게 그대로예요"] * 4))); pump()      # 어떤 글꼴이어도 두 줄이 넘게
need = m.lbl_sub.heightForWidth(m.lbl_sub.width())
check(need >= 2 * m.lbl_sub.fontMetrics().height() and m.lbl_sub.height() >= need, "글이 두 줄이 넘어도 작은 창에서 잘리지 않음")
m.btn_pause.click(); m.btn_release.click()
check(w.worker.cmds == ["pause", "release_all"], "작은 창 [일시정지]·[모두 끄기] → 실행에 전달")
w.showMinimized(); pump(); m.btn_main.click(); pump()
check(not w.isMinimized() and w.tabs.currentWidget() is w.tab_run, "[큰 창] → 메인 창 실행 탭")
m.btn_run.click(); pump()          # 정지 → toggle_run → _stop_worker
w.worker = None; w._worker_finished(); pump()
check(m.lbl_status.text() == "멈춤" and m.btn_run.text() == "▶ 시작" and not m.btn_pause.isEnabled(), "멈추면 작은 창도 멈춤")
m.close(); pump()
w.toggle_run(); pump()
check(m.isVisible(), "작은 창을 닫아도 다음 실행 때 다시 뜸")
w.worker = None; w._worker_finished(); pump()

# 3) 실행 중에 끄면 바로 사라지고, 저장은 멈춘 뒤
w.worker = FakeWorker()
w.chk_mini.setChecked(False); pump(0.9)
check(w.mini is None, "작은 창 끄면 바로 사라짐")
check(saved()["ui"]["mini_window"] is True, "실행 중에는 저장을 미룸")
w.worker = None; w._worker_finished(); pump(0.3)
check(saved()["ui"]["mini_window"] is False, "멈추면 꺼진 값 저장")

# 4) 트레이 (offscreen은 트레이가 없을 수 있어서 가짜로)
gui_mini.tray_available = lambda: True
w.chk_tray.setChecked(True); pump(0.9)
check(w.tray is not None and saved()["ui"]["tray"] is True, "트레이 켜기 → 아이콘 만들고 저장")
t = w.tray
check("멈춤" in t.toolTip() and t.act_run.text() == "▶ 시작" and not t.act_pause.isEnabled(), "트레이: 멈춤 상태")
t.act_run.trigger(); pump()
check(started[-1] == "live" and t.act_run.text() == "■ 정지", "트레이 [▶ 시작] → 실행")
w.on_live(snap); pump()
check("smile" in t.toolTip(), "트레이 툴팁이 실행 상태를 따라감")
t.act_release.trigger()
check(w.worker.cmds == ["release_all"], "트레이 [모두 끄기] → 실행에 전달")
w.worker = None; w._worker_finished(); pump()
w.chk_tray.setChecked(False); pump(0.9)
check(w.tray is None and saved()["ui"]["tray"] is False, "트레이 끄기 → 아이콘 치우고 저장")

# 5) 저장된 값으로 다시 열면 그대로
c2 = saved(); c2["ui"]["mini_window"] = True; core.save_config(c2)
w.reload_config(); pump()
check(w.chk_mini.isChecked() and w.mini is not None, "다시 읽으면 작은 창 설정 유지")
check(not alerts, f"알림창 없음 {alerts}")

w.close(); pump()
check(w.mini is None or not w.mini.isVisible(), "메인 창을 닫으면 작은 창도 닫힘")
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
