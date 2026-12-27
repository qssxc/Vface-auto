"""VTS 상태 확인 (마법사·편집 탭·목록 보기용)."""
from . import paths
from .inputs.vbridger import is_sending, select_custom_inputs, select_default_inputs
from .inputs.vts import face_inputs
from .vts_api import VTSClient


def input_names(d, cfg):
    """VTS가 준 입력 목록(InputParameterListRequest의 답) → (VTS 입력, VBridger 입력)에서 배우는 값 이름.
    실제로 배우는 값과 달라지지 않게 vface/inputs와 같은 함수로 골라요."""
    base = [p["name"] for p in d.get("defaultParameters", [])]
    made = [p["name"] for p in select_custom_inputs(d.get("customParameters", []), cfg)]
    return face_inputs(base, cfg), select_default_inputs(base, cfg) + made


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
            info["inputs"], info["vbridger_inputs"] = input_names(d, cfg)
            custom = d.get("customParameters", [])
            info["custom_inputs"] = [(p["name"], p.get("addedBy", "")) for p in custom]
            # VTS 기본 값은 VBridger가 없어도 있으니까, VBridger가 있는지는 커스텀 값으로 봐요
            made = select_custom_inputs(custom, cfg)
            info["vbridger_custom"] = [p["name"] for p in made]
            info["vbridger_found"] = any("vbridger" in str(p.get("addedBy", "")).lower() for p in custom)
            # VBridger를 꺼도 이름은 VTS에 남아요. 지금 쓰는 중인지는 값이 오는지로 봐요
            info["vbridger_sending"] = info["vbridger_found"] and is_sending(made)
        except Exception:
            info.update(inputs=[], custom_inputs=[], vbridger_inputs=[], vbridger_custom=[], vbridger_found=False,
                        vbridger_sending=False)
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
            vts_names, vb_names = input_names(vts.request("InputParameterListRequest"), cfg)
            inputs = vb_names if paths.SOURCE == "vbridger" else vts_names
        except Exception:
            inputs = []
    finally:
        vts.close()
    return hk, ex, inputs
