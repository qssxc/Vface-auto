"""화면 테마: 밝게/어둡게 전환, 설정 저장, 글자 색(tone)이 테마를 따라가는지, 코드에 색이 직접 남지 않았는지"""
import os, sys, json, re, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox, QLabel
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
import gui_theme as theme
import vts_auto_gui as G
G.MainWindow.error = lambda self, msg, title='오류': print('[알림창]', title, str(msg)[:200])

ROOT = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.gettempdir()) / "app_theme"
cfg = json.loads(json.dumps(core.DEFAULT_CONFIG)); cfg["setup_done"] = True
cfg.pop("ui")                       # 예전 config (ui 없음) → 기본값 system
setup_app(tmp, cfg)
core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
core.load_config()

app = QApplication(sys.argv)
fails = []
def check(ok, msg):
    print(("OK  " if ok else "FAIL") + "  " + msg)
    if not ok: fails.append(msg)
def pump(n=20):
    for _ in range(n): app.processEvents()

# 1) 예전 config도 기본값 system으로 읽혀요
c = core.load_config()
check(c["ui"]["theme"] == "system", "ui.theme 기본값 = system")

w = G.MainWindow(); w.resize(1180, 800); w.show(); pump()
check(theme.current_mode() == "system", "시작할 때 config의 테마 적용")
check(w.cmb_theme.currentData() == "system", "설정 탭 콤보 = system")

# 2) 어둡게: 바로 바뀌고 저장돼요
w.cmb_theme.setCurrentIndex(w.cmb_theme.findData("dark")); pump()
check(theme.is_dark(), "어둡게 고르면 바로 어두워짐")
check(app.palette().color(app.palette().ColorRole.Window).lightness() < 80, "창 배경이 어두운 색")
saved = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
check(saved["ui"]["theme"] == "dark", "고르자마자 config.json에 저장")
check(w.cfg["ui"]["theme"] == "dark", "메인 창 cfg에도 반영")
check(theme.c("strong") in w.lbl_info.text() and theme.PALETTES["light"]["strong"] not in w.lbl_info.text(), "상태 칩이 어두운 테마 색으로 다시 그려짐")

# tone이 붙은 글자는 테마 색으로 칠해져요
lab = theme.set_tone(QLabel("x"), "muted"); lab.show(); pump()
check(lab.palette().color(lab.foregroundRole()).name() == theme.PALETTES["dark"]["muted"], "tone=muted 글자 = 어두운 테마 muted 색")
w.tabs.setCurrentWidget(w.tab_settings); pump()
w.grab().save(str(tmp / "theme_dark.png"))

# 3) 다른 설정 [저장]도 테마를 지켜요
w.save_settings(); pump()
check(json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["ui"]["theme"] == "dark", "[저장] 뒤에도 dark 유지")
check(theme.is_dark(), "[저장] → 다시 읽기 뒤에도 어두움")

# 4) 밝게로 돌아오기
w.cmb_theme.setCurrentIndex(w.cmb_theme.findData("light")); pump()
check(not theme.is_dark(), "밝게 고르면 밝아짐")
check(app.palette().color(app.palette().ColorRole.Window).lightness() > 180, "창 배경이 밝은 색")
check(lab.palette().color(lab.foregroundRole()).name() == theme.PALETTES["light"]["muted"], "tone=muted 글자 = 밝은 테마 muted 색")
w.grab().save(str(tmp / "theme_light.png"))

# 5) 마법사도 같은 테마로 열려요
from wizard import SetupWizard
w.cmb_theme.setCurrentIndex(w.cmb_theme.findData("dark")); pump()
dlg = SetupWizard(w, w.cfg); dlg.show(); pump()
check(theme.is_dark(), "마법사가 열려도 어두운 테마 유지")
dlg.grab().save(str(tmp / "theme_wizard_dark.png")); dlg.reject()

# 6) 잘못된 값은 system으로
theme.apply("purple"); check(theme.current_mode() == "system", "모르는 테마 이름 → system")

# 7) GUI 코드에 색을 직접 적지 않았는지 (색은 gui_theme.py에만)
pat = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![0-9a-fA-F])|setStyleSheet\(")
for f in ("vts_auto_gui.py", "wizard.py", "editor.py", "gui_common.py", "gui_mini.py"):
    left = [f"{f}:{i}" for i, line in enumerate((ROOT / f).read_text(encoding="utf-8").splitlines(), 1)
            if pat.search(line)]
    check(not left, f"{f}: 직접 적은 색 없음" + (f" → {left}" if left else ""))

w.close(); w.shutdown()
print("스크린샷:", tmp)
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
