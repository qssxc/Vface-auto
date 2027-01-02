"""연습 → 실제 실행: 위쪽 [▶ 시작] 버튼(어느 탭에서든), 안내 카드, [실제로 실행하기] (베타 테스터 의견)"""
import os, sys, json, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
import vts_auto_gui as G
alerts = []
G.MainWindow.error = lambda self, msg, title="오류": alerts.append((title, str(msg)[:200]))

tmp = Path(tempfile.gettempdir()) / "app_practice"
cfg = json.loads(json.dumps(core.DEFAULT_CONFIG)); cfg["setup_done"] = True; cfg["hotkeys"]["enabled"] = False
cfg["vts"]["port"] = 8993
cfg["labels"] = [{"key": "1", "name": "neutral"}, {"key": "2", "name": "talking"},
                 {"key": "3", "name": "웃음", "group": "face", "action": {"type": "expression", "file": "Smile.exp3.json"}},
                 {"key": "4", "name": "XD", "group": "face", "action": {"type": "expression", "file": "XD.exp3.json"}}]
cfg["motions"] = []
setup_app(tmp, cfg)
core.load_config()
vts = MockVTS(port=8993)
vts.expr = {"Smile.exp3.json": False, "XD.exp3.json": False}

face = {"now": "n"}                  # 지금 짓는 표정 (테스트가 바꿔요)
broken = {"on": False}
class Live(FakeSource):
    def __init__(self, names):
        super().__init__([("n", 600)], vts_frame, names)
    def read(self):
        self.seq[self.i] = face["now"]
        return super().read()
def factory(c, names):
    if broken["on"]:
        raise core.AppError("VTube Studio에 연결할 수 없어요")
    return Live(names or VTS_NAMES[:18])
core.SOURCE_FACTORY = factory

app = QApplication(sys.argv)
fails = []
def check(ok, msg):
    print(("OK  " if ok else "FAIL") + "  " + msg)
    if not ok: fails.append(msg)
def pump(t=0.2):
    e = time.monotonic() + t
    while time.monotonic() < e: app.processEvents(); time.sleep(0.01)
def until(cond, t=8):
    e = time.monotonic() + t
    while time.monotonic() < e and not cond(): pump(0.05)
    return bool(cond())
def shown(x):                        # 다른 탭에 있어도 숨김 표시가 없는지
    return not x.isHidden()

w = G.MainWindow(); w.resize(1180, 800); w.show(); pump()

# 1) 학습 전: 버튼은 모든 탭에서 보이지만 누를 수 없어요
vis = []
for i in range(w.tabs.count()):
    w.tabs.setCurrentIndex(i); pump(0.05); vis.append(w.btn_run.isVisible())
check(all(vis), "[▶ 시작]이 모든 탭에서 보임")
check(not w.btn_run.isEnabled() and "학습" in w.btn_run.toolTip(), "학습 전에는 못 누르고, 까닭은 도움말에")
check(not shown(w.guide), "실행 전에는 안내 카드 없음")

# 2) 학습이 끝나면 켜져요
write_samples(core.DATA_PATH, [(n, st, 200) for n, st in (("neutral", "n"), ("talking", "talk"), ("웃음", "smile"), ("XD", "xd"))],
              vts_frame, VTS_NAMES[:18])
w.refresh_all()
check(w.data_step[0] == "train" and w.btn_train.property("primary") and not w.btn_run.property("primary"), "학습할 차례 → [학습 시작]만 강조")
core.train_model(core.load_config())
w.refresh_all(); w._on_vts_status({"ok": True, "version": "1.0"}); pump()
check(w.btn_run.isEnabled() and w.btn_run.property("primary") and not w.btn_train.property("primary"), "준비됨 → [▶ 시작]만 강조")
check("방송할 때 [▶ 시작]" in w.lbl_next.text(), "준비됨 → 방송할 때 누르라는 안내")

# 3) 연습: 다른 탭에서 눌러도 실행 탭으로 와서 시작, VTS 표정은 안 바뀜
w.chk_dry.setChecked(True)
check(w.btn_run.text() == "▶ 연습 시작", "'연습'을 켜면 버튼도 [▶ 연습 시작]")
w.tabs.setCurrentWidget(w.tab_settings); pump()
w.btn_run.click()
check(until(lambda: "[연습]" in w.run_status.text()) and w.tabs.currentWidget() is w.tab_run, "설정 탭에서 시작 → 실행 탭에서 연습 시작")
check(w.btn_run.text() == "■ 정지", "실행 중 → [■ 정지]")
check("지금은 연습" in w.lbl_guide.text() and shown(w.btn_real) and not w.btn_real.property("primary"), "연습 안내와 [실제로 실행하기]")
face["now"] = "smile"
check(until(lambda: "잘 인식돼요" in w.lbl_guide.text()), "표정이 켜지면 '잘 인식돼요! 이제 실제로 켜 볼까요?'")
check("켜진 표정: 웃음" in w.lbl_guide_sub.text() and "아직 안 켜진 표정: XD" in w.lbl_guide_sub.text(), f"어느 표정이 됐는지 ({w.lbl_guide_sub.text()!r})")
check(w.btn_real.property("primary") and not w.btn_run.property("primary"), "이제 [실제로 실행하기]를 강조")
w.grab().save(str(tmp / "practice_ok.png"))
check(vts.count("ExpressionActivationRequest") == 0, "연습에서는 VTS 표정을 안 건드림")

# 4) [실제로 실행하기] → 연습이 꺼지고 바로 실제로 시작
w.btn_real.click()
check(until(lambda: vts.expr["Smile.exp3.json"]), "[실제로 실행하기] → VTS 표정이 켜짐")
check(not w.chk_dry.isChecked() and "[연습]" not in w.run_status.text(), "'연습' 체크가 꺼짐")
check("방송하는 동안" in w.lbl_guide.text() and "최소화" in w.lbl_guide_sub.text() and not shown(w.btn_real), "실행 중 → 방송하는 동안 켜 두라는 안내")
w.grab().save(str(tmp / "practice_real.png"))
w.tabs.setCurrentWidget(w.editor); pump()
check("방송하는 동안" in w.lbl_next.text(), "다른 탭에서도 위쪽 줄에 안내")
w.btn_run.click()
check(until(lambda: w.worker is None) and w.tabs.currentWidget() is w.editor, "다른 탭에서 바로 정지 (탭은 그대로)")
check(until(lambda: not vts.expr["Smile.exp3.json"]), "멈추면 켜 둔 표정을 꺼 줌")
check(w.btn_run.text() == "▶ 시작" and not shown(w.guide), "멈춤 → [▶ 시작], 안내 카드 없음")

# 5) 연습을 그냥 멈춰도 다음에 할 일이 남아 있어요 → 위쪽 줄의 [실제로 실행하기]로 시작
face["now"] = "n"
w.chk_dry.setChecked(True); w.btn_run.click(); until(lambda: "[연습]" in w.run_status.text()); pump(0.3)
w.btn_run.click(); until(lambda: w.worker is None); pump()
check("연습을 멈췄어요" in w.lbl_guide.text() and shown(w.btn_real), "연습을 멈춰도 [실제로 실행하기]가 남음")
check("href='real'" in w.lbl_next.text(), "위쪽 줄에도 [실제로 실행하기]")
w.tabs.setCurrentWidget(w.tab_mine); w._next_clicked("real")
check(until(lambda: w.run_status.text() == "대기 중") and not w.chk_dry.isChecked() and w.tabs.currentWidget() is w.tab_run, "누르면 실제로 시작")
w.btn_run.click(); until(lambda: w.worker is None); pump()

# 6) 연습을 시작하지 못했으면 이어 주지 않아요
broken["on"] = True
w.chk_dry.setChecked(True); w.btn_run.click()
check(until(lambda: alerts) and until(lambda: w.worker is None), "연결 오류 알림")
check(not shown(w.guide), "시작도 못 한 연습에는 [실제로 실행하기] 안내 없음")
broken["on"] = False; alerts.clear(); w.chk_dry.setChecked(False)

# 7) 바꾸자마자 시작해도 바꾼 설정으로, 잘못된 설정이면 시작하지 않고 설정 탭에 까닭
w.tabs.setCurrentWidget(w.tab_settings); pump()
w.sld_sens.setValue(3)
w.btn_run.click(); until(lambda: w.run_status.text() == "대기 중")
check(w.worker and abs(w.worker.session.cfg["detection"]["on_threshold"] - 0.65) < 1e-6, "방금 바꾼 민감도로 시작")
w.btn_run.click(); until(lambda: w.worker is None); pump()
w.tabs.setCurrentWidget(w.tab_settings); pump()
w.dsp_off.setValue(0.9); w.btn_run.click(); pump()
check(w.worker is None and w.tabs.currentWidget() is w.tab_settings and "저장하지 못했어요" in w.lbl_settings_state.text(), "잘못된 설정 → 시작하지 않고 설정 탭에 까닭")
w.reload_config(); w._save_timer.stop()

# 8) 표정 녹화 중에는 시작하지 않아요
w.tabs.setCurrentWidget(w.tab_rec); pump()
w.rec_running = lambda: True; w.rec_page.recording = True
w.btn_run.click(); pump()
check(w.worker is None and w.tabs.currentWidget() is w.tab_rec and alerts and alerts[-1][0] == "알림", "표정 녹화 중 → 시작하지 않고 알림")
w.rec_page.recording = False; del w.rec_running; alerts.clear()

# 9) 연습 중에 창을 닫아도 다시 시작하지 않아요
w.chk_dry.setChecked(True); w.btn_run.click(); until(lambda: "[연습]" in w.run_status.text())
w._go_real = True; w.close(); pump(0.5)
check(w.worker is None or not w.worker.isRunning(), "창을 닫으면 실제 실행으로 이어지지 않음")
check(not alerts, f"알림창 없음 {alerts}")
print("스크린샷:", tmp)
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
