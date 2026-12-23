"""4단계: 학습 결과를 쉬운 판정으로, 설정 탭은 바꾸면 바로 저장, 빈 화면에 다음 할 일 안내"""
import os, sys, json, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox, QLabel, QPushButton
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
import vts_auto_gui as G
from gui_common import judge_row
alerts = []
G.MainWindow.error = lambda self, msg, title="오류": alerts.append((title, msg))

tmp = Path(tempfile.gettempdir()) / "app_friendly"
cfg = json.loads(json.dumps(core.DEFAULT_CONFIG)); cfg["setup_done"] = True; cfg["hotkeys"]["enabled"] = False
cfg["vts"]["port"] = 8996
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

# 1) 판정 기준
J = lambda rec, fp: judge_row({"recall": rec, "fp_talking": fp, "fp_other": 0})["level"]
check(J(0.95, 0.02) == "good", "잡아냄 95% · 잘못 켜짐 2% → 좋아요")
check(J(0.82, 0.02) == "fair", "잡아냄 82% → 괜찮아요")
check(J(0.95, 0.08) == "fair", "잘못 켜짐 8% → 괜찮아요")
check(J(0.60, 0.02) == "weak", "잡아냄 60% → 더 녹화해 주세요")
check(J(0.95, 0.20) == "weak", "잘못 켜짐 20% → 더 녹화해 주세요")
check(judge_row(None)["level"] == "none" and judge_row({"recall": None})["level"] == "none", "점수 없음 → 학습했어요")

w = G.MainWindow(); w.resize(1180, 800); w.show(); pump()
w.watcher.status.disconnect()          # VTS가 없는 포트라 상태 감시가 '꺼짐'으로 덮어쓰지 않게
w._on_vts_status({"ok": True}); pump()

# 2) 빈 화면 안내
check("녹화하러 가기" in w.lbl_run_hint.text() and not w.lbl_run_hint.isHidden(), "실행 탭: 녹화부터 하라는 안내")
check(w.bars_prob.empty_text.startswith("[▶ 시작]"), "실행 탭: 빈 막대 대신 안내 문구")
check(not w.lbl_mine_empty.isHidden() and not w.btn_mine.isEnabled(), "방송 후보: 녹화 없음 안내, [후보 찾기] 꺼짐")
w.tabs.setCurrentWidget(w.tab_mine); w.stream_seg.set_current(1); pump()
w.lbl_mine_empty.linkActivated.emit("stream"); pump()
check(w.stream_seg.current() == 0, "안내 링크 → [● 방송 녹화] 화면")
check("아직 학습할 수 없어요" in w.lbl_train_head.text(), "학습 화면: 녹화 부족이면 학습할 수 없다고 안내")

# 3) 학습 → 표정별 결과
names_in = VTS_NAMES[:18]
plan = [(n, st, 200) for n, st in (("neutral", "n"), ("talking", "talk"), ("xd_face", "xd"), ("happy", "smile"))]
write_samples(core.DATA_PATH, plan, vts_frame, names_in)
w.refresh_all(); pump()
check("학습 시작" in w.lbl_train_head.text(), f"녹화 다 됨 → 학습 시작 안내 ({w.lbl_train_head.text()})")
w.train(); pump(0.3)
end = time.monotonic() + 120
while w.task and time.monotonic() < end: pump(0.2)
pump(0.3)
row_labels = [w.train_rows.itemAt(i).widget() for i in range(w.train_rows.count() - 1)]
texts = [x.findChild(QLabel).text() for x in row_labels]
check(len(texts) == 2 and all(any(k in t for k in ("좋아요", "괜찮아요", "더 녹화해 주세요", "학습했어요")) for t in texts),
      f"표정마다 판정 한 줄 ({len(texts)}개)")
check(not w.train_detail.isVisible(), "숫자 표는 접혀 있음")
w.btn_train_detail.click(); pump()
check(w.train_detail.isVisible() and w.tbl_eval.rowCount() >= 1, "[숫자로 자세히 보기] → 표가 보임")
check("학습" in w.lbl_train_head.text(), f"결과 제목: {w.lbl_train_head.text()}")
check(w.lbl_run_hint.isHidden(), "준비됨 → 실행 탭 안내 사라짐")
w.grab().save(str(tmp / "friendly_train.png"))

# 약한 표정에는 [이 표정 더 녹화] 버튼 → 표정 녹화 화면으로
w.on_trained({"labels": ["happy"], "rows": [{"label": "happy", "recall": 0.5, "recall_talking": 0.5, "fp_talking": 0.0, "fp_other": 0.0}],
              "counts": {}}); pump()
btns = [b for b in w.train_list.findChildren(QPushButton) if b.text() == "이 표정 더 녹화"]
check(len(btns) == 1 and "더 녹화해 주세요" in w.lbl_train_head.text(), "약한 표정 → [이 표정 더 녹화] 버튼, 제목에 안내")
opened = []
w.toggle_rec_page = lambda: opened.append(1)
btns[0].click(); pump()
check(w.tabs.currentWidget() is w.tab_rec and w.rec_seg.current() == 0 and opened, "[이 표정 더 녹화] → 표정 녹화 화면, 입력 켜기")
del w.toggle_rec_page

# 4) 설정 탭: 바꾸면 바로 저장
w.tabs.setCurrentWidget(w.tab_settings); pump()
w.dsp_manual.setValue(23); pump(0.9)
check(saved()["manual"]["hold_sec"] == 23, "손 떼는 시간 바꾸면 0.5초 뒤 저장")
check("저장했어요" in w.lbl_settings_state.text(), "저장했어요 표시")
w.sld_sens.setValue(0); pump(0.9)
check(saved()["detection"]["on_threshold"] == 0.88, "민감도 슬라이더 → 바로 저장")
w.chk_manual.setChecked(False); w.chk_manual.setChecked(True); w.dsp_manual.setValue(31); pump(0.9)
check(saved()["manual"]["hold_sec"] == 31, "여러 번 바꿔도 마지막 값으로 저장")
# 잘못된 값은 저장하지 않고 탭 안에 알려요 (알림창 없이)
alerts.clear()
w.dsp_off.setValue(0.95); pump(0.9)
check(saved()["detection"]["off_threshold"] != 0.95, "꺼지는 기준 ≥ 켜지는 기준 → 저장 안 함")
check("저장하지 못했어요" in w.lbl_settings_state.text() and not alerts, "문제는 알림창 없이 탭 안에 표시")
w.dsp_off.setValue(0.5); pump(0.9)
check(saved()["detection"]["off_threshold"] == 0.5, "고치면 바로 저장")
# 공통 기준을 바꾸면 같은 값을 쓰던 표정만 따라 바뀌고, [표정·움직임] 탭도 새 값으로 (옛 값을 다시 저장하지 않게)
trig = [l for l in w.cfg["labels"] if l.get("action")]
c0 = saved(); own = trig[0]["name"]
next(l for l in c0["labels"] if l["name"] == own)["on_threshold"] = 0.91
core.save_config(c0); w.reload_config(); pump()
w.dsp_on.setValue(0.8); pump(0.9)
on = {l["name"]: l["on_threshold"] for l in saved()["labels"] if l.get("action")}
check(on[own] == 0.91 and len(on) > 1 and all(v == 0.8 for n, v in on.items() if n != own), f"공통 기준 → 따로 정한 표정은 그대로 {on}")
shown = {r["name"].text(): round(r["spins"]["on_threshold"].value(), 2) for r in w.editor.labels.rows if r["name"].text() in on}
check(shown == on and not w.editor.dirty, f"표정·움직임 탭도 새 기준 {shown}")
# 단축키가 같으면 저장 안 함
w.txt_hk["pause"].set_combo("<f9>"); w.txt_hk["mark"].set_combo("<f9>"); w._settings_changed(); pump(0.9)
check(saved()["hotkeys"]["mark"] != "<f9>" and "단축키가 같아요" in w.lbl_settings_state.text(), "같은 단축키 → 저장 안 하고 안내")
w.txt_hk["mark"].set_combo("<f10>"); w._settings_changed(); pump(0.9)
check(saved()["hotkeys"]["mark"] == "<f10>" and saved()["hotkeys"]["pause"] == "<f9>", "고치면 단축키 저장")
# 실행 중에는 기다렸다가 멈추면 저장
class FakeWorker:
    kind = "live"
    def isRunning(self): return True
w.worker = FakeWorker()
w.dsp_manual.setValue(44); pump(0.9)
check(saved()["manual"]["hold_sec"] == 31 and "멈추면 저장" in w.lbl_settings_state.text(), "실행 중 → 저장 미루고 안내")
w.worker = None; w._flush_settings(); pump()
check(saved()["manual"]["hold_sec"] == 44, "멈추면 미뤘던 설정 저장")
# 다른 설정을 읽어 들이는 동안에는 저장하지 않아요
before = core.CONFIG_PATH.stat().st_mtime_ns
w.reload_config(); pump(0.9)
check(core.CONFIG_PATH.stat().st_mtime_ns == before, "다시 읽기만 해서는 저장 안 함")
check(not any(b.text() == "저장" for b in w.tab_settings.findChildren(QPushButton)), "설정 탭에 [저장] 버튼 없음")
w.grab().save(str(tmp / "friendly_settings.png"))

w.close(); w.shutdown()
print("스크린샷:", tmp)
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
