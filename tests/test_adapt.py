"""웹캠 전용 값(bs:)을 쓰는 움직임 → VTS/VBridger 값(in:)으로 자동 변환, 웹캠 선택지 숨김"""
import os, sys, json, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_vts import MockVTS

perk = {"param": "AutoEarPerk", "type": "level", "driven_by": ["bs:eyeWideLeft", "bs:eyeWideRight"],
        "input": [0.2, 0.7], "range": [0, 15]}
puff = {"param": "AutoPuff", "type": "level", "driven_by": "bs:cheekPuff", "range": [0, 10]}
odd = {"param": "AutoOdd", "type": "level", "driven_by": "bs:noseSneerLeft", "range": [0, 10]}
lab = {"param": "AutoTailWag", "type": "wag", "driven_by": "big_smile"}

# 1) 변환 규칙
m, notes = core.adapt_motions([perk, puff, odd, lab], "vts")
print("\n".join(notes))
assert m[0]["driven_by"] == ["in:EyeOpenLeft", "in:EyeOpenRight"] and m[0]["input"] == [0.91, 1.06]
assert m[1]["driven_by"] == "in:CheekPuff" and "input" not in puff and m[1]["input"] == [0.0, 1.0]
assert m[2]["driven_by"] == "bs:noseSneerLeft" and "맞는 값이 없어요" in notes[2]
assert m[3] == lab and perk["driven_by"][0] == "bs:eyeWideLeft", "원본은 그대로"
assert core.adapt_motions([perk], "webcam")[0] == [perk]
m, _ = core.adapt_motions([dict(puff, driven_by="in:cheekPuff"), dict(puff, driven_by="in:CheekPuff")], "vts")
assert m[0]["driven_by"] == "in:CheekPuff" and m[1]["driven_by"] == "in:CheekPuff", "in:웹캠이름도 변환, VTS 이름은 그대로"
# VBridger: 같은 이름의 커스텀 값이 있으면 그대로(0~1), 없으면 VTS 기본 값
m, _ = core.adapt_motions([perk, puff], "vbridger", ["EyeWideLeft", "EyeWideRight", "CheekPuff", "JawOpen"])
assert m[0]["driven_by"] == ["in:EyeWideLeft", "in:EyeWideRight"] and m[0]["input"] == [0.2, 0.7]
assert m[1]["driven_by"] == "in:CheekPuff"
# 없으면 VBridger가 VTS 기본 입력에 넣는 값(EyeOpen = 1 − 깜빡임 + 크게 뜨기/2, 원래 숫자 그대로)에 맞춘 범위
m, _ = core.adapt_motions([perk], "vbridger", ["EyeOpenLeft", "EyeOpenRight", "MouthSmile"])
assert m[0]["driven_by"] == ["in:EyeOpenLeft", "in:EyeOpenRight"] and m[0]["input"] == [1.1, 1.35], m[0]
# 섞인 경우: 눈 뜨기와 웃음은 변환식이 달라서 첫 번째 것만
m, notes = core.adapt_motions([dict(perk, driven_by=["bs:eyeWideLeft", "bs:mouthSmileLeft"])], "vts")
assert m[0]["driven_by"] == "in:EyeOpenLeft" and "대응 없음" in notes[0]

# 2) 실행: VTS 입력에서 bs:cheekPuff 움직임이 실제로 움직임
cfg = json.load(open(str(Path(__file__).resolve().parents[1] / "config.json")))
cfg["input"] = {"source": "vts", "vts_fps": 50}
cfg["motions"][2] = dict(puff, param="AutoEarPerk", range=[0, 15])
cfg["manual"] = {"enabled": False}; cfg["hotkeys"] = {"enabled": False}
setup_app("/tmp/app_adapt", cfg)
cfg = core.load_config()
vts = MockVTS(port=8001)
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False}
ST = {"s": "n"}
vts.inputs = lambda: vts_frame(ST["s"], time.monotonic())
rec = core.RecordSession(cfg)
for lb, st, n in [("neutral", "n", 120), ("talking", "talk", 120), ("big_smile", "smile", 100), ("sad", "sad", 100),
                  ("xd_face", "xd", 100), ("pout", "n", 0)]:
    if not n: continue
    ST["s"] = st; rec.start(lb)
    for _ in range(n): rec.step()
    rec.stop(); rec.step()
rec.close(); core.train_model(cfg)
core._recent.clear()
sess = core.LiveSession(cfg, hotkeys=False)
assert any("웹캠 값 ['cheekPuff'] → ['CheekPuff']" in l for l in core.recent_log(30))
vals = {}
for st in ("n", "puff"):
    ST["s"] = st; t0 = time.monotonic(); v = []
    while time.monotonic() - t0 < 1.2:
        s = sess.step(); v.append(s["values"].get("AutoEarPerk", 0))
    vals[st] = max(v[-10:])
sess.close()
print("볼 부풀리기(bs:cheekPuff → in:CheekPuff) 귀:", vals)
assert vals["puff"] > 10 and vals["n"] < 1
assert json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["motions"][2]["driven_by"] == "bs:cheekPuff", \
    "실행만으로 config를 바꾸지 않아요"

# 3) 편집 탭: 불러올 때 바꿔 보여 주고, 저장하면 반영
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication(sys.argv)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.information = staticmethod(lambda *a, **k: None)
from editor import ExpressionEditor
ed = ExpressionEditor()
ed.vts_info = core.check_vts(cfg)
ed.load(cfg)
assert ed.dirty and "바꿨어요" in ed.status.text()
motions, errs = ed.motions.build()
card = next(m for m in motions if m["param"] == "AutoEarPerk")
assert card["driven_by"] == "in:CheekPuff", card
# '반응할 표정' 목록에는 실제로 배우는 얼굴 값만 나와요 (골라도 안 움직이는 마우스·얼굴 위치 값은 없어요)
shown = [d[3:] for _, d in ed.motions.driver_choices if d.startswith("in:")]
assert "MouthSmile" in shown and not [n for n in shown if n.startswith(("Mouse", "Hand", "FacePosition"))], shown
assert sorted(shown) == sorted(core.load_model()["features"]), "목록 = 학습에 쓴 값"

# 4) 웹캠 선택지 숨김
import wizard as W
wz = W.SetupWizard(None, cfg)
ip = next(p for p in wz.pages if isinstance(p, W.InputPage))
assert ip.cam_card.isHidden()
wcfg = json.loads(json.dumps(cfg)); wcfg["input"]["source"] = "webcam"
wz2 = W.SetupWizard(None, wcfg)
assert not next(p for p in wz2.pages if isinstance(p, W.InputPage)).cam_card.isHidden()
print("ADAPT OK")
