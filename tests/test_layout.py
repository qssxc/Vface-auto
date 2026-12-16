"""메인 창 구조 (2단계): 탭 순서, 녹화·학습 / 방송 녹화·후보 묶음, 로그 접기, '다음 할 일' 안내"""
import os, sys, json, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
import vts_auto_gui as G
alerts = []

tmp = Path(tempfile.gettempdir()) / "app_layout"
cfg = json.loads(json.dumps(core.DEFAULT_CONFIG)); cfg["setup_done"] = True; cfg["hotkeys"]["enabled"] = False
cfg["vts"]["port"] = 8997           # VTS 없음 (아무도 안 듣는 포트)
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

w = G.MainWindow(); w.resize(1180, 800); w.show(); pump()
def fake_error(self, msg, title="오류"):   # 알림창 대신 기록
    alerts.append((title, msg))
G.MainWindow.error = fake_error

# 1) 탭 순서
names = [w.tabs.widget(i) for i in range(w.tabs.count())]
check(names == [w.editor, w.tab_rec, w.tab_run, w.tab_mine, w.tab_settings], "탭 순서: 표정·움직임 → 녹화·학습 → 실행 → 방송 → 설정")
check(w.rec_seg.stack.indexOf(w.tab_train) == 1, "학습 화면은 녹화·학습 탭 안 두 번째")

# 2) 녹화가 없으면 녹화부터 안내하고, 그 탭에서 시작해요
check(w.data_step[0] == "record", f"다음 할 일 = 녹화 ({w.data_step[2]})")
check(w.tabs.currentWidget() is w.tab_rec and w.rec_seg.current() == 0, "켜자마자 녹화·학습 탭의 표정 녹화 화면")
check("녹화하러 가기" in w.lbl_next.text(), "안내 줄에 [녹화하러 가기]")

# VTS가 꺼져 있으면 녹화보다 VTS 켜기를 먼저 안내해요
w._on_vts_status({"ok": False}); pump()
check(w.next_step == "vts", "VTS 꺼짐 → 다음 할 일 = VTS 켜기")
w._on_vts_status({"ok": True, "version": "1.0"}); pump()
check(w.next_step == "record", "VTS 켜짐 → 다시 녹화 안내")

# 3) 녹화 데이터를 넣으면 학습을 안내해요
names_in = VTS_NAMES[:18]
plan = [(n, st, 200) for n, st in (("neutral", "n"), ("talking", "talk"), ("xd_face", "xd"), ("happy", "smile"))]
write_samples(core.DATA_PATH, plan, vts_frame, names_in)
w.refresh_all(); pump()
check(w.data_step[0] == "train", f"녹화 다 됨 → 다음 할 일 = 학습 ({w.data_step[2]})")
# VTS가 꺼져 있어도 학습은 할 수 있어요
w._on_vts_status({"ok": False}); pump()
check(w.next_step == "train", "VTS 꺼져도 학습 안내는 그대로")
w._on_vts_status({"ok": True}); pump()

# 4) [학습하기] → 녹화·학습 탭의 학습 화면에서 학습
w.tabs.setCurrentWidget(w.tab_settings); pump()
w._next_clicked("train"); pump(0.3)
check(w.tabs.currentWidget() is w.tab_rec and w.rec_seg.current() == 1, "[학습하기] → 학습 화면으로")
end = time.monotonic() + 120
while w.task and time.monotonic() < end: pump(0.2)
pump(0.3)
check(w.data_step[0] == "run", f"학습 끝 → 다음 할 일 = 실행 ({w.data_step[2]})")
w._next_clicked("run"); pump()
check(w.tabs.currentWidget() is w.tab_run, "[실행하러 가기] → 실행 탭")

# 5) 다시 켜면 준비된 상태라 실행 탭부터 열려요
w.close(); w.shutdown(); pump()
G.MainWindow.error = fake_error
w = G.MainWindow(); w.resize(1180, 800); w.show(); pump()
check(w.tabs.currentWidget() is w.tab_run, "준비된 상태로 켜면 실행 탭부터")

# 6) 로그: 평소에는 접혀 있고 마지막 한 줄만, 오류 때 펼쳐져요
check(not w.logbox.isVisible() and w.lbl_last_log.isVisible(), "로그 창은 접혀 있고 마지막 줄만 보임")
core.log("[테스트] 마지막 줄"); pump()
check(w.lbl_last_log.text() == "[테스트] 마지막 줄", "마지막 로그 한 줄이 아래에 보임")
w.btn_log.click(); pump()
check(w.logbox.isVisible() and not w.lbl_last_log.isVisible(), "[로그 보기] → 펼쳐짐")
w.btn_log.click(); pump()
check(not w.logbox.isVisible(), "[로그 접기] → 접힘")
core.log("[오류] 테스트 오류"); pump()
check(w.logbox.isVisible(), "[오류] 로그가 오면 자동으로 펼쳐짐")
w.show_log(False)

# 7) 녹화 중에는 학습 화면으로 못 옮겨요
w.tabs.setCurrentWidget(w.tab_rec); w.rec_seg.set_current(0); pump()
w.rec_running = lambda: True; w.rec_page.recording = True
alerts.clear()
w.rec_seg.set_current(1); pump()
check(w.rec_seg.current() == 0 and alerts and alerts[-1][0] == "알림", "녹화 중 → 학습 화면으로 안 옮겨지고 알림")
check(w.rec_seg.buttons[0].isChecked() and not w.rec_seg.buttons[1].isChecked(), "버튼 표시도 그대로")
w.rec_page.recording = False; del w.rec_running

# 8) 방송 녹화·후보 탭
check([b.text() for b in w.stream_seg.buttons] == ["● 방송 녹화", "후보 찾기"], "방송 탭: [방송 녹화] [후보 찾기]")
w.tabs.setCurrentWidget(w.tab_mine); w.stream_seg.set_current(1); pump()
check(w.lst_sessions.isVisible(), "후보 찾기 화면에 방송 목록")
w.grab().save(str(tmp / "layout_mine.png"))
w.tabs.setCurrentWidget(w.tab_rec); pump(); w.grab().save(str(tmp / "layout_rec.png"))

w.close(); w.shutdown()
print("스크린샷:", tmp)
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
