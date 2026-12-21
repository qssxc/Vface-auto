"""실행 옵션 정리: [표정 켜고 끄기] 하나로 (시작 전·실행 중·단축키), [★ 표시]는 방송 녹화 중에만, 일시정지 버튼 글자
(test_webcam_live 다음에 — 학습된 웹캠 앱을 써요)"""
import os, sys, json, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
import vts_auto_gui as G
alerts = []
G.MainWindow.error = lambda self, msg, title="오류": alerts.append((title, str(msg)[:200]))

core.CONFIG_PATH = Path("/tmp/app_webcam/config.json"); core.DATA_ROOT = Path("/tmp/app_webcam/data")
core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
cfg = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
cfg["hotkeys"] = core.DEFAULT_CONFIG["hotkeys"] | {"enabled": False}; cfg["setup_done"] = True
cfg["triggers_enabled"] = False                          # 꺼 둔 채로 시작
core.CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
core.load_config()
SCHED = [("n", 1), ("smile", 6), ("n", 60)]
core.SOURCE_FACTORY = lambda c, names: FakeSource(SCHED, bs_frame, names)

fails = []
def check(ok, msg):
    print(("OK  " if ok else "FAIL") + "  " + msg)
    if not ok: fails.append(msg)
def saved():
    return json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))

# 1) 코어: 꺼 두고 시작해도 실행 중에 켤 수 있어요
s = core.LiveSession(core.load_config(), dry_run=True, hotkeys=False)
check(s.triggers_on is False and bool(s.engine.groups), "triggers_enabled=false → 꺼진 채 시작, 표정 그룹은 있음")
s.command("toggle_triggers"); s.step()
check(s.triggers_on is True, "실행 중에 표정 on/off 켜기")
s.close()

app = QApplication(sys.argv)
def pump(t=0.2):
    e = time.monotonic() + t
    while time.monotonic() < e: app.processEvents(); time.sleep(0.01)
w = G.MainWindow(); w.show()
try:
    w.watcher.status.disconnect()
except Exception:
    pass
pump()

# 2) 화면: 겹치던 옵션이 하나로
check(not hasattr(w, "chk_params"), "실행 탭 [파라미터만] 없앰")
check(w.tab_run.isAncestorOf(w.chk_triggers) and not w.tab_settings.isAncestorOf(w.chk_triggers),
      "[표정 켜고 끄기]는 실행 탭에만 (설정 탭에서 뺌)")
check([b.text() for b in w.run_cmd_btns] == ["⏸ 일시정지", "■ 모두 끄기", "★ 표시"], "실행 버튼: 일시정지·모두 끄기·표시 ([표정 on/off 전환] 버튼 없앰)")
check(not w.chk_triggers.isChecked(), "저장된 값(꺼짐)으로 체크 해제")

# 3) 시작 전에 켜면 바로 저장
w.chk_triggers.setChecked(True); pump()
check(saved()["triggers_enabled"] is True, "시작 전에 켜면 바로 저장")

# 4) 방송 녹화 없이 실행 → [★ 표시] 꺼짐, 실행 중에 끄면 실행에도 반영
w.chk_dry.setChecked(True); w.chk_log.setChecked(False)
w.toggle_run(); pump(2.5)
check(w.worker is not None and w.run_cmd_btns[0].isEnabled() and not w.btn_mark.isEnabled(), "방송 녹화 안 하면 [★ 표시] 꺼짐")
check(w.chk_triggers.isEnabled() and not w.chk_dry.isEnabled() and not w.chk_log.isEnabled(), "실행 중: 표정 on/off만 바꿀 수 있음")
w.chk_triggers.setChecked(False); pump(1.0)
check(saved()["triggers_enabled"] is False, "실행 중에 바꿔도 다음 실행을 위해 저장")
check("파라미터만" in w.run_status.text(), f"상태 = 파라미터만 ({w.run_status.text()})")
# 단축키처럼 실행에만 명령 → 체크가 따라오고, 멈추면 저장된 값으로
w.worker.command("toggle_triggers"); pump(1.0)
check(w.chk_triggers.isChecked(), "단축키로 켜면 체크도 따라감")
check(saved()["triggers_enabled"] is False, "단축키로 바꾼 건 저장 안 함")
w.btn_pause.click(); pump(0.8)
check(w.btn_pause.text() == "▶ 다시 시작", "일시정지하면 [▶ 다시 시작]")
w.btn_pause.click(); pump(0.8)
check(w.btn_pause.text() == "⏸ 일시정지", "다시 누르면 [⏸ 일시정지]")
w.toggle_run(); pump(1.0)
check(w.worker is None and not w.chk_triggers.isChecked(), "멈추면 저장된 값(꺼짐)으로 돌아옴")
check(not any(b.isEnabled() for b in w.run_cmd_btns) and w.chk_dry.isEnabled(), "멈추면 버튼 꺼지고 옵션 다시 켜짐")

# 5) 방송도 녹화하면 [★ 표시] 켜짐
w.chk_log.setChecked(True)
w.toggle_run(); pump(2.0)
check(w.btn_mark.isEnabled(), "방송도 녹화 → [★ 표시] 켜짐")
w.toggle_run(); pump(1.0)

check(not alerts, f"알림창 없음 {alerts}")
w.close(); pump()
c = saved(); c["triggers_enabled"] = True; core.save_config(c)   # 다른 테스트가 같은 앱을 써요
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
