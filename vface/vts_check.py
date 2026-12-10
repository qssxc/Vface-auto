"""VTS 상태 확인 (마법사·편집 탭·목록 보기용)."""
from . import paths
from .inputs.vbridger import select_custom_inputs
from .vts_api import VTSClient


def check_vts(cfg):
    """VTS 연결·인증·모델·트래킹 상태를 한 번에 확인 (마법사용)."""
    vts = VTSClient(cfg["vts"], role="확인")
    try:
        vts.authenticate()
        info = {"model": "", "model_loaded": False}
        try:
            cm = vts.request("CurrentModelRequest")
            info.update(model=cm.get("modelName", ""), model_loaded=bool(cm.get("modelLoaded")))
        except Exception:
            pass
        info["expressions"] = vts.expressions()
        info["hotkeys"] = vts.hotkeys()
        try:
            d = vts.request("InputParameterListRequest")
            info["inputs"] = [p["name"] for p in d.get("defaultParameters", [])]
            custom = d.get("customParameters", [])
            info["custom_inputs"] = [(p["name"], p.get("addedBy", "")) for p in custom]
            info["vbridger_inputs"] = [p["name"] for p in select_custom_inputs(custom, cfg)]
            info["vbridger_found"] = any("vbridger" in str(p.get("addedBy", "")).lower() for p in custom)
        except Exception:
            info.update(inputs=[], custom_inputs=[], vbridger_inputs=[], vbridger_found=False)
        try:
            info["face_found"] = bool(vts.request("FaceFoundRequest").get("found"))
        except Exception:
            info["face_found"] = None
        return info
    finally:
        vts.close()


def list_vts(cfg):
    """VTS 모델의 핫키·표정 파일·입력값 목록."""
    vts = VTSClient(cfg["vts"], role="목록")
    try:
        vts.authenticate()
        hk = vts.hotkeys()
        ex = vts.expressions()
        try:
            d = vts.request("InputParameterListRequest")
            if paths.SOURCE == "vbridger":
                inputs = [p["name"] for p in select_custom_inputs(d.get("customParameters", []), cfg)]
            else:
                inputs = [p["name"] for p in d.get("defaultParameters", [])]
        except Exception:
            inputs = []
    finally:
        vts.close()
    return hk, ex, inputs
