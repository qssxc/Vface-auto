"""VTube Studio API 클라이언트 (웹소켓 · 인증 · 이벤트 · 핫키·표정·파라미터)."""
import json
import select
import threading
import uuid

from . import paths
from .config import plugin_ids
from .logs import AppError, log


# ----------------------------------------------------------------------------
# VTube Studio API
# ----------------------------------------------------------------------------
class VTSError(Exception):
    pass


class VTSClient:
    def __init__(self, vcfg, role="제어"):
        import websocket
        self.vcfg = vcfg
        self.role = role
        self.events = []
        self.lock = threading.Lock()
        url = f"ws://{vcfg['host']}:{vcfg['port']}"
        try:
            self.ws = websocket.create_connection(url, timeout=10)
        except Exception as e:
            raise AppError(f"VTube Studio({url})에 연결할 수 없어요: {e}\n"
                           "VTS 설정 → 'Start API (allow plugins)'가 켜져 있는지, 포트가 맞는지 확인하세요.")

    def _take(self, msg):
        if str(msg.get("messageType", "")).endswith("Event"):
            self.events.append(msg)

    def request(self, msg_type, data=None, timeout=10):
        rid = uuid.uuid4().hex[:16]
        msg = {"apiName": "VTubeStudioPublicAPI", "apiVersion": "1.0", "requestID": rid, "messageType": msg_type}
        if data is not None:
            msg["data"] = data
        with self.lock:
            self.ws.settimeout(timeout)
            self.ws.send(json.dumps(msg))
            while True:
                resp = json.loads(self.ws.recv())
                if resp.get("requestID") == rid:
                    break
                self._take(resp)  # 기다리는 동안 들어온 이벤트는 보관
        if resp.get("messageType") == "APIError":
            raise VTSError(resp.get("data", {}).get("message", "알 수 없는 오류"))
        return resp.get("data", {})

    def poll_events(self):
        """기다리지 않고, 쌓인 이벤트를 꺼내요."""
        import websocket
        with self.lock:
            try:
                self.ws.settimeout(0.5)     # 메시지가 반쯤 왔을 때만 잠깐 기다려요 (request는 스스로 다시 정해요)
                while True:
                    r, _, _ = select.select([self.ws.sock], [], [], 0)
                    if not r:
                        break
                    # control_frame=True: 연결 확인 신호(ping)에 답만 하고 바로 돌아와요.
                    # 그냥 recv()는 그다음 메시지가 올 때까지 기다려서, 그동안 표정 감지가 통째로 멈췄어요
                    op, data = self.ws.recv_data(control_frame=True)
                    if op == websocket.ABNF.OPCODE_TEXT:
                        self._take(json.loads(data))
                    elif op == websocket.ABNF.OPCODE_CLOSE:
                        break
            except Exception:
                pass
            out, self.events = self.events, []
        return out

    def subscribe(self, event_name, config=None):
        return self.request("EventSubscriptionRequest",
                            {"eventName": event_name, "subscribe": True, "config": config or {}})

    def _ids(self):
        return plugin_ids(self.vcfg)

    def _auth(self, token):
        name, dev = self._ids()
        d = self.request("AuthenticationRequest", {
            "pluginName": name, "pluginDeveloper": dev, "authenticationToken": token})
        return bool(d.get("authenticated"))

    def authenticate(self):
        if paths.TOKEN_PATH.exists() and self._auth(paths.TOKEN_PATH.read_text().strip()):
            return
        log("[안내] VTube Studio에 뜬 플러그인 허용 팝업에서 'Allow'를 눌러주세요...")
        name, dev = self._ids()
        d = self.request("AuthenticationTokenRequest", {"pluginName": name, "pluginDeveloper": dev}, timeout=180)
        token = d["authenticationToken"]
        paths.DATA_ROOT.mkdir(parents=True, exist_ok=True)
        paths.TOKEN_PATH.write_text(token)
        if not self._auth(token):
            raise AppError("VTS 인증에 실패했어요. 팝업에서 허용했는지 확인하세요.")
        log("[안내] VTS 인증 완료 (토큰 저장됨, 다음부터는 팝업 없음)")

    def hotkeys(self):
        return self.request("HotkeysInCurrentModelRequest", {}).get("availableHotkeys", [])

    def expressions(self):
        return self.request("ExpressionStateRequest", {"details": False}).get("expressions", [])

    def trigger_hotkey(self, hotkey_id):
        self.request("HotkeyTriggerRequest", {"hotkeyID": hotkey_id})

    def create_parameter(self, name, lo, hi, default, explanation=""):
        self.request("ParameterCreationRequest", {
            "parameterName": name, "explanation": explanation or "VTS Auto Expression",
            "min": lo, "max": hi, "defaultValue": default})

    def inject(self, values):
        """VTS는 1초 넘게 값이 안 오면 원래대로 돌려요 → 매 프레임 보내요."""
        if values:
            self.request("InjectParameterDataRequest", {
                "faceFound": False, "mode": "set",
                "parameterValues": [{"id": k, "value": float(v)} for k, v in values.items()]})

    def set_expression(self, file, active, fade=0.25):
        self.request("ExpressionActivationRequest", {"expressionFile": file, "active": active, "fadeTime": fade})

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass

def vts_api_state(vcfg, timeout=1.5):
    """인증 없이 VTS API가 켜져 있는지만 확인 (상태 표시용)."""
    import websocket
    ws = websocket.create_connection(f"ws://{vcfg['host']}:{vcfg['port']}", timeout=timeout)
    try:
        rid = uuid.uuid4().hex[:8]
        ws.send(json.dumps({"apiName": "VTubeStudioPublicAPI", "apiVersion": "1.0", "requestID": rid,
                            "messageType": "APIStateRequest"}))
        while True:
            r = json.loads(ws.recv())
            if r.get("requestID") == rid:
                d = r.get("data", {})
                return {"ok": bool(d.get("active", True)), "version": d.get("vTubeStudioVersion", "")}
    finally:
        ws.close()
