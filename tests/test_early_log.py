"""로그 창이 생기기 전에 온 로그, 로그 창에서 난 오류 때문에 프로그램이 죽지 않는지
(예전에는 오류 → 로그 → 오류가 끝없이 돌아서 스택 오버플로로 통째로 죽었어요)"""
import os, sys, json
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication
import vts_auto_gui as G

c = json.loads(json.dumps(core.DEFAULT_CONFIG)); c["setup_done"] = True; c["hotkeys"]["enabled"] = False
setup_app(Path(tempfile.gettempdir()) / "app_early_log", c)
logdir = core.enable_file_log()
app = QApplication(sys.argv)

# 1) 로그 창이 만들어지기 전에 로그가 와도 죽지 않고, 창이 생기면 그대로 보여요
class EarlyWindow(G.MainWindow):
    def _build(self):
        core.log("[테스트] 로그 창보다 먼저 온 로그")
        super()._build()

w = EarlyWindow()
app.processEvents()
assert "[테스트] 로그 창보다 먼저 온 로그" in w.logbox.toPlainText(), w.logbox.toPlainText()[-300:]
print("이른 로그 OK")

# 2) 로그 창에서 오류가 나도 오류 → 로그 → 오류가 끝없이 돌지 않아요
calls = []
def broken(s):
    calls.append(s)
    raise RuntimeError("로그 창 오류 (테스트)")
w._append_log = broken
w.bus.line.disconnect()
w.bus.line.connect(broken)
core.log("[테스트] 오류를 부르는 로그")
app.processEvents()
assert 1 <= len(calls) <= 2, f"로그 창이 {len(calls)}번 불렸어요 (반복되면 안 돼요)"
logtxt = "".join(p.read_text(encoding="utf-8") for p in logdir.glob("*.log"))
assert "로그 창 오류 (테스트)" in logtxt, "오류가 로그 파일에 남아야 해요"
print(f"오류 반복 없음 OK (로그 창 호출 {len(calls)}번)")

core.set_log_handler(None)
w.shutdown()
print("OK")
