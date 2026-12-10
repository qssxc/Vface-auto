"""VTS 플러그인 이름·개발자 이름: 0.9.3 이전 기본값("me", 2자)이 저장된 config도 연결되는지"""
import json
from helpers import *
from mock_vts import MockVTS

vts = MockVTS(port=8001)
vts.inputs = lambda: {"MouthSmile": .5}

# 1) 새로 만든 기본 config
setup_app("/tmp/app_ids", {}); core.CONFIG_PATH.unlink()
cfg = core.load_config()
print("기본값:", cfg["vts"]["plugin_name"], "/", cfg["vts"]["plugin_developer"])
assert core.check_vts(cfg)["model_loaded"]

# 2) 이전 버전이 저장한 "me"
old = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8")); old["vts"]["plugin_developer"] = "me"
setup_app("/tmp/app_ids", old)
cfg = core.load_config()
assert cfg["vts"]["plugin_developer"] == "Vface-auto", cfg["vts"]
assert core.check_vts(cfg)["model_loaded"]

# 3) config를 거치지 않고 잘못된 값이 들어와도 요청할 때 고쳐서 보냄
c = core.VTSClient({"host": "localhost", "port": 8001, "plugin_name": "AE", "plugin_developer": " "})
core.TOKEN_PATH.unlink(missing_ok=True); c.authenticate(); c.close()

# 4) 진짜 VTS 오류 문구 → 쉬운 안내
from gui_common import friendly_error
head, todo, _ = friendly_error("You didn't provide a developer name or the developer name you provided is invalid. Check the documentation.")
print(head); assert "플러그인 이름" in head
# 학습 라이브러리 DLL 오류 → 런타임 설치 안내
head, todo, _ = friendly_error("Failed to load dynlib/dll 'C:\\x\\_internal\\sklearn\\.libs\\vcomp140.dll'. Most likely ...")
print(head); assert "윈도우 구성 요소" in head and "vc_redist" in todo
from vface import winlibs
assert winlibs.preload() == [], "리눅스·개발 환경에서는 아무것도 안 해요"
print("PLUGIN IDS OK")
