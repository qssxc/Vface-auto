"""상단 상태 표시·문제 보고 정보·로그 파일·쉬운 오류 문구 (test_wizard 다음에)"""
import os, sys, json, time, threading
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.information = staticmethod(lambda *a, **k: None)
import vts_auto_gui as G
from gui_common import friendly_error

core.CONFIG_PATH = Path("/tmp/app_wizard/config.json"); core.DATA_ROOT = Path("/tmp/app_wizard/data"); core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8")); c["setup_done"] = True; c["hotkeys"]["enabled"] = False; c["vts"]["port"] = 8001
core.CONFIG_PATH.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
logdir = core.enable_file_log()
vts = MockVTS(port=8001)
app = QApplication(sys.argv)
w = G.MainWindow(); w.resize(1280, 860); w.show()
def pump(t):
    e = time.monotonic() + t
    while time.monotonic() < e: app.processEvents(); time.sleep(0.01)
strip = lambda h: re.sub("<[^>]+>", "", h).replace("&nbsp;", " ")
import re
pump(1.5)
print("1) VTS 켜짐:", strip(w.lbl_info.text()))
w.grab().save("/tmp/status_ok.png")
time.sleep(1.1); core.DATA_PATH.touch(); w.refresh_all(); pump(0.2)
print("2) 녹화 추가 후:", strip(w.lbl_info.text()))
w.cfg["vts"]["port"] = 8999; pump(4)
print("3) VTS 꺼짐:", strip(w.lbl_info.text()))
w.grab().save("/tmp/status_off.png")
w.copy_diagnostics()
txt = QApplication.clipboard().text()
print("4) 복사된 정보 앞부분:\n   " + "\n   ".join(txt.splitlines()[:9]))
print("   줄 수:", len(txt.splitlines()), "| 얼굴 값 숫자 행 포함?", any(l.count(",") > 40 for l in txt.splitlines()))
def boom(): raise RuntimeError("테스트용 스레드 오류")
t = threading.Thread(target=boom, name="worker-x"); t.start(); t.join()
log_txt = "".join(p.read_text(encoding="utf-8") for p in logdir.glob("app_*.log"))
print("5) 로그 파일에 스레드 오류 기록:", "테스트용 스레드 오류" in log_txt, "| 상태 변화 기록:", "[상태] VTube Studio 연결 안 됨" in log_txt)
for m in ["VTube Studio(ws://localhost:8001)에 연결할 수 없어요: [WinError 10061] 대상 컴퓨터에서 연결을 거부했으므로",
          "Traceback (most recent call last):\n  File x\nKeyError: 'labels'",
          "[Errno 13] Permission denied: 'C:\\\\Program Files\\\\VTSAuto\\\\data\\\\samples.csv'",
          "카메라 0번을 열 수 없어요. 다른 프로그램(VTS 웹캠 트래킹 등)이 쓰고 있는지, 설정의 카메라 번호가 맞는지 확인하세요."]:
    h, todo, d = friendly_error(m)
    print("6) 오류 →", h, "|", todo[:50], "| 자세히:", bool(d))
w.close()
