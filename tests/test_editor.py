"""표정·움직임 화면: VTS 목록 불러오기 → 이름 바꾸기·표정 추가·움직임 추가/삭제·세기 조절 → 저장 결과 확인 (test_wizard 다음에)"""
import os, sys, json, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS
from PySide6.QtWidgets import QApplication, QMessageBox
import vts_auto_gui as G
G.MainWindow.error = lambda self, msg, title='오류': print('[알림창]', title, str(msg)[:200])
from PySide6.QtWidgets import QMessageBox as _QMB
_QMB.information = staticmethod(lambda *a, **k: None)

core.CONFIG_PATH = Path("/tmp/app_wizard/config.json"); core.DATA_ROOT = Path("/tmp/app_wizard/data"); core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8")); c["setup_done"] = True; c["hotkeys"]["enabled"] = False
core.CONFIG_PATH.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
vts = MockVTS(port=8001)
vts.expr = {f: False for f in ["XD.exp3.json", "Pout.exp3.json", "TailWag.exp3.json", "Tilt.exp3.json", "Surprise.exp3.json"]}
vts.hotkeys = [{"name": "Sparkle", "hotkeyID": "hkS", "type": "TriggerAnimation"}]
vts.inputs = lambda: vts_frame("n", time.monotonic())
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.warning = staticmethod(lambda *a, **k: print("[경고창]", a[2]))
app = QApplication(sys.argv)
w = G.MainWindow(); w.resize(1280, 900); w.show()
def pump(t):
    e = time.monotonic() + t
    while time.monotonic() < e: app.processEvents(); time.sleep(0.01)
before = core.sample_counts()
w.tabs.setCurrentWidget(w.editor); pump(0.3)
ed = w.editor
ed.b_vts.click()
while w.task: pump(0.1)
pump(0.3)
w.grab().save("/tmp/ed_1_loaded.png")
rows = {r["name"].text(): r for r in ed.labels.rows}
print("표정 행:", list(rows), "| 드롭다운:", [rows["xd_face"]["combo"].itemText(i) for i in range(rows["xd_face"]["combo"].count())])
rows["갸웃"]["name"].setText("고개갸웃")
rows["갸웃"]["solo"].setChecked(True)                    # 고개 기울이기는 얼굴 표정과 동시에
new = ed.labels.add_row()
new["name"].setText("놀람")
new["combo"].setCurrentIndex(new["combo"].findData("expression|Surprise.exp3.json"))
cards = {c.param.text(): c for c in ed.motions.cards}
cards["AutoTailWag"].strength.setValue(42); cards["AutoTailWag"].speed.setValue(4); cards["AutoTailWag"].idle.setChecked(False)
ed.motions._remove(cards["AutoEarPerk"], ask=False)
ed.motions.add_template("ear_perk")
perk = ed.motions.cards[-1]
perk.driver.setCurrentIndex(perk.driver.findData("놀람"))
pump(0.3)
w.grab().save("/tmp/ed_2_edited.png")
print("저장 전 변경 표시:", ed.dirty)
ok = ed.save(); pump(0.5)
print("저장:", ok, "| 상태:", ed.status.text().replace("<b>", "").replace("</b>", "").replace("<br>", " / "))
cfg = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
for l in cfg["labels"]:
    print("  ", l["key"], l["name"], l.get("group"), l.get("action"), "말하면서" if l.get("allow_talking") else "")
for m in cfg["motions"]:
    print("  ", {k: m[k] for k in m if k in ("param", "type", "driven_by", "amplitude", "speed_hz", "range", "idle", "attack", "release")})
after = core.sample_counts()
print("녹화 이름 이동:", before.get("갸웃"), "→ 고개갸웃", after.get("고개갸웃"), "| 갸웃 남음:", after.get("갸웃"))
core.validate_motions(core.fill_defaults(cfg)); print("motions 검사 통과")
w.tabs.setCurrentWidget(w.editor); pump(0.3); w.grab().save("/tmp/ed_3_saved.png")
w.close()
