"""표정·움직임 탭에서 두 표정의 이름을 서로 맞바꿔도 녹화 데이터가 섞이지 않는지"""
import os, sys, json, csv
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from PySide6.QtWidgets import QApplication, QMessageBox
import editor as E

app = QApplication(sys.argv)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.warning = staticmethod(lambda *a, **k: print("[경고창]", a[2]))

c = json.loads(json.dumps(core.DEFAULT_CONFIG)); c["hotkeys"]["enabled"] = False
c["labels"] = [{"key": "0", "name": "neutral"}, {"key": "1", "name": "talking"},
               {"key": "2", "name": "happy", "group": "face", "action": {"type": "expression", "file": "Smile.exp3.json"}},
               {"key": "3", "name": "sad", "group": "face", "action": {"type": "expression", "file": "Sad.exp3.json"}}]
setup_app(Path(tempfile.gettempdir()) / "app_rename_swap", c)
cfg = core.load_config()
VALUE = {"n": 0.0, "h": 1.0, "s": 2.0}
write_samples(core.DATA_PATH, [("neutral", "n", 20), ("happy", "h", 30), ("sad", "s", 40)],
              lambda st, t: [VALUE[st]], ["ValueA"])

ed = E.ExpressionEditor()
ed.load(cfg)
rows = {r["name"].text(): r for r in ed.labels.rows}
rows["happy"]["name"].setText("sad")
rows["sad"]["name"].setText("happy")
assert ed.save(), "저장이 안 됐어요"

with open(core.DATA_PATH, newline="", encoding="utf-8") as f:
    vals = {}
    for r in csv.DictReader(f):
        vals.setdefault(r["label"], set()).add(float(r["ValueA"]))
counts = core.sample_counts()
print("저장 뒤 개수:", counts, "| 값:", vals)
assert counts.get("sad") == 30 and counts.get("happy") == 40, f"이름을 맞바꾼 뒤 개수가 맞지 않아요: {counts}"
assert vals["sad"] == {1.0} and vals["happy"] == {2.0}, f"녹화 데이터가 섞였어요: {vals}"
files = {l["name"]: (l.get("action") or {}).get("file") for l in json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["labels"]}
assert files["sad"] == "Smile.exp3.json" and files["happy"] == "Sad.exp3.json", files
print("이름 맞바꾸기 OK")

# 레이블이 32개를 넘어도 키가 겹치거나 비지 않아요 (예전에는 None이 들어가 설정을 못 불러왔어요)
assert core.free_key(core.KEY_CHARS) == "k1" and core.free_key(list(core.KEY_CHARS) + ["k1"]) == "k2"
for i in range(40):
    r = ed.labels.add_row(); r["name"].setText(f"expr{i}")
assert ed.save(), "표정이 많을 때 저장이 안 됐어요"
keys = [str(l["key"]) for l in core.load_config()["labels"]]
assert len(keys) == len(set(keys)) and all(keys), f"키가 겹치거나 비었어요: {keys}"
cfg2 = core.load_config()
from vface.mining import next_free_key
k = next_free_key(cfg2)
assert k and k not in keys, k
print(f"레이블 {len(keys)}개, 다음 키 {k} OK")
print("OK")
