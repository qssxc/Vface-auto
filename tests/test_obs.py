"""OBS 화면 받기: 인증·소스 목록·스크린샷 / 녹화·방송 녹화 화면이 OBS 화면으로 / OBS가 꺼지면 얼굴 그림으로, 다시 켜지면 복구 /
느린 OBS에서 간격 늘리기 / 그냥 실행할 때는 안 받기 / 비밀번호는 data 폴더에만 / 문제 보고 정보 / 설정 화면 저장"""
import os, sys, json
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import *
from mock_obs import MockOBS
import cv2

PORT = 4466
c = json.loads(json.dumps(core.DEFAULT_CONFIG)); c["hotkeys"]["enabled"] = False
c["obs"].update(enabled=True, port=PORT, source="카메라", fps=5, retry_sec=0.5)
tmp = setup_app(Path(tempfile.gettempdir()) / "app_obs", c)
cfg = core.load_config()
obs = MockOBS(port=PORT, password="secret")
OC = cfg["obs"]

def logs():
    return "\n".join(core.recent_log(400))

def expect_error(fn, text):
    try:
        fn()
    except core.AppError as e:
        assert text in str(e), str(e)
        return str(e)
    raise AssertionError(f"오류가 나야 해요: {text}")

# 1) 인증
expect_error(lambda: core.OBSClient(OC, "wrong"), "OBS 비밀번호가 맞지 않아요")
expect_error(lambda: core.OBSClient(OC, ""), "OBS 비밀번호가 필요해요")
cl = core.OBSClient(OC, "secret")
srcs = cl.sources()
assert "카메라" in srcs and "장면" in srcs, srcs
expect_error(lambda: cl.screenshot("없는소스"), "찾지 못했어요")
img = core.decode_jpg(cl.screenshot("카메라", 320))
assert img.shape == (180, 320, 3), img.shape
obs.data_uri = False                                     # 순수 base64로 와도 읽어요
assert core.decode_jpg(cl.screenshot("카메라", 64)).shape[1] == 64
obs.data_uri = True
assert obs.shots[-1][1]["imageFormat"] == "jpg" and obs.shots[-1][1]["imageWidth"] == 64
cl.close()
print("인증·소스 목록·스크린샷 OK")

# 2) 쉬운 오류 문구가 VTS 오류와 섞이지 않아요
from gui_common import friendly_error
msg = expect_error(lambda: core.OBSClient(OC, "wrong"), "OBS")
assert friendly_error(msg)[0] == "OBS 비밀번호를 확인해 주세요.", friendly_error(msg)
msg = expect_error(lambda: core.OBSClient(dict(OC, port=4499), "secret"), "OBS WebSocket")
assert friendly_error(msg)[0] == "OBS에 연결하지 못했어요.", friendly_error(msg)
print("쉬운 오류 문구 OK")

# 3) 비밀번호는 data 폴더에만, 연결 확인
core.save_password("secret")
assert core.password_path().read_text(encoding="utf-8") == "secret"
assert core.password_path().parent == core.DATA_ROOT
assert "secret" not in core.CONFIG_PATH.read_text(encoding="utf-8")
res = core.obs_check(OC)                                  # 저장된 비밀번호 사용
assert res["ms"] is not None and res["size"] == (320, 180) and "카메라" in res["sources"], res
print(f"연결 확인 OK ({res['ms']:.0f}ms)")

# 4) 녹화·방송 녹화: 화면은 OBS, 값은 그대로
NAMES = ["ValueA", "ValueB"]
core.SOURCE_FACTORY = lambda cfg, names: FakeSource([("n", 60)], lambda st, t: [0.1, 0.2], names or NAMES)

def run(session, sec):
    out, end = None, time.monotonic() + sec
    while time.monotonic() < end:
        s = session.step()
        if s is None:
            break
        out = s
    return out

def is_green(img):
    b, g, r = img.reshape(-1, 3).mean(0)
    return g > 150 and b < 60 and r < 60

rec = core.RecordSession(cfg)
assert isinstance(rec.src, core.OBSPreviewSource), type(rec.src)
rec.start("neutral")
s = run(rec, 1.5)
assert s["face"] and is_green(s["image"]) and s["image"].shape == (180, 320, 3), s["image"].shape
rec.close()
assert core.load_segments()[0][0][1][0].tolist() == [0.1, 0.2], "녹화 값은 OBS와 상관없이 입력에서 와야 해요"
n_before = len(obs.shots)
st = core.StreamSession(cfg, hotkeys=False)
run(st, 1.5)
st.close()
sess = sorted(core.STREAMS_DIR.glob("*"))[-1]
thumbs = sorted((sess / "thumbs").glob("*.jpg"))
assert thumbs and is_green(cv2.imread(str(thumbs[-1]))), "방송 녹화 썸네일이 OBS 화면이어야 해요"
got = len(obs.shots) - n_before
assert 3 <= got <= 12, f"초당 5장 설정인데 1.5초에 {got}장을 받았어요"
print(f"녹화·방송 녹화 화면 OK (방송 녹화 1.5초에 OBS 요청 {got}번)")

# 5) 그냥 실행할 때는 받지 않아요 (preview=False), 웹캠 입력은 OBS를 안 써요
raw = core.open_source(cfg, NAMES, preview=False)
assert not isinstance(raw, core.OBSPreviewSource); raw.close()
assert not core.wants_obs(dict(cfg, input=dict(cfg["input"], source="webcam")))
assert not core.wants_obs(dict(cfg, obs=dict(cfg["obs"], source="")))
print("실행 중에는 안 받기 OK")

# 6) OBS가 꺼지면 얼굴 그림(원래 화면)으로, 다시 켜지면 복구
core._recent.clear()
rec = core.RecordSession(cfg)
assert is_green(run(rec, 1.0)["image"])
obs.stop()
s = run(rec, 4.0)                                        # 마지막 화면이 3초 넘게 오래되면 원래 화면으로
assert not is_green(s["image"]) and s["image"].mean() < 5, "OBS가 꺼졌는데 오래된 화면을 계속 보여 줘요"
assert logs().count("OBS 화면을 받지 못해서") == 1, "경고는 한 번만 보여야 해요"
obs = MockOBS(port=PORT, password="secret"); obs.color = (0, 220, 0)
s = run(rec, 3.0)
assert is_green(s["image"]) and "다시 연결됐어요" in logs(), "OBS가 다시 켜졌는데 복구되지 않았어요"
rec.close()
print("OBS 꺼짐 → 원래 화면 → 다시 연결 OK")

# 7) 느린 OBS: 간격을 늘려요
obs.delay = 0.3
fr = core.OBSFrames(cfg)
time.sleep(2.5)
assert fr.interval > fr.base * 1.4, (fr.interval, fr.base)
assert "느려서" in logs()
slow_iv = fr.interval
obs.delay = 0.0
time.sleep(3.0)
assert fr.interval < slow_iv, "OBS가 다시 빨라졌는데 간격이 줄지 않아요"
fr.close()
print(f"느린 OBS 간격 늘리기 OK ({fr.base:.2f}초 → {slow_iv:.2f}초 → {fr.interval:.2f}초)")

# 8) 문제 보고 정보: OBS 상태는 넣고 비밀번호는 넣지 않아요
d = core.diagnostics(cfg)
assert "OBS 화면: 켬" in d and "비밀번호 있음" in d and "secret" not in d, d[:600]
print("문제 보고 정보 OK")

# 9) 설정 화면: 저장하면 config.json에는 비밀번호 없이, 비밀번호는 data 폴더에
core.SOURCE_FACTORY = None
from PySide6.QtWidgets import QApplication, QMessageBox
QMessageBox.information = staticmethod(lambda *a, **k: None)
import vts_auto_gui as G
errors = []
G.MainWindow.error = lambda self, msg, title="오류": errors.append(str(msg))
app = QApplication(sys.argv)
w = G.MainWindow()
assert w.chk_obs.isChecked() and w.txt_obs_pw.text() == "secret" and w.cmb_obs_src.currentText() == "카메라"
w.cmb_obs_src.setEditText(""); w.save_settings()
assert not errors and "소스를 골라" in w.lbl_settings_state.text(), (errors, w.lbl_settings_state.text())
w.cmb_obs_src.setEditText("VTube Studio"); w.txt_obs_pw.setText("newpass"); w.chk_obs_run.setChecked(True)
w.save_settings()
saved = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["obs"]
assert saved["source"] == "VTube Studio" and saved["use_in_run"] and "password" not in saved, saved
assert "newpass" not in core.CONFIG_PATH.read_text(encoding="utf-8") and core.load_password() == "newpass"
w.txt_obs_pw.setText(""); w.save_settings()
assert not core.password_path().exists(), "비밀번호를 지우면 파일도 지워야 해요"
w.shutdown()
print("설정 화면 저장 OK")
print("OK")
