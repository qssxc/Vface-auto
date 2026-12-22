"""OBS에서 화면 받아오기 (obs-websocket v5).

방송 카메라는 OBS가 쓰고 있어서 이 도구가 직접 열 수 없어요. 대신 OBS에게 소스의 스크린샷을 달라고 해요.
받은 화면은 미리보기·방송 녹화 썸네일에만 쓰고, 학습에는 쓰지 않아요 (학습 값은 VTS/VBridger에서 받아요).
OBS 부담을 줄이려고 작게(기본 너비 320), 드물게(기본 초당 2장), JPG로 받고, 응답이 느리면 간격을 스스로 늘려요.
비밀번호는 config.json이 아니라 data/obs_password.txt에 둬요 (data 폴더는 git에 올리지 않아요).
"""
import base64
import hashlib
import json
import struct
import threading
import time
import uuid

from . import paths
from .logs import AppError, log


OBS_STATE = {}          # 문제 보고용: 연결 상태·평균 응답 시간·간격 (비밀번호는 넣지 않아요)
SLOW_SEC = 0.15         # 한 장에 이보다 오래 걸리면 OBS가 바쁜 걸로 보고 간격을 늘려요
MAX_INTERVAL = 5.0


class OBSError(Exception):
    """OBSError(문구, 코드). 코드는 종료 코드(4009 등)나 요청 상태 코드(600 등)."""

    def __str__(self):
        return str(self.args[0]) if self.args else ""


# ----------------------------------------------------------------------------
# 비밀번호 (data 폴더에 따로)
# ----------------------------------------------------------------------------
def password_path():
    return paths.DATA_ROOT / "obs_password.txt"


def load_password():
    p = password_path()
    try:
        return p.read_text(encoding="utf-8").strip() if p.exists() else ""
    except Exception:
        return ""


def save_password(pw):
    p = password_path()
    pw = (pw or "").strip()
    if not pw:
        if p.exists():
            p.unlink()
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(pw, encoding="utf-8")


def auth_string(password, salt, challenge):
    """obs-websocket v5 인증: base64(sha256(base64(sha256(비밀번호+salt)) + challenge))"""
    secret = base64.b64encode(hashlib.sha256((password + salt).encode("utf-8")).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode("utf-8")).digest()).decode()


# ----------------------------------------------------------------------------
# 클라이언트
# ----------------------------------------------------------------------------
class OBSClient:
    def __init__(self, ocfg, password=None, timeout=3.0):
        import websocket
        self._ws_mod = websocket
        url = f"ws://{ocfg.get('host') or 'localhost'}:{int(ocfg.get('port') or 4455)}"
        try:
            self.ws = websocket.create_connection(url, timeout=timeout)
        except Exception as e:
            raise AppError(f"OBS WebSocket({url})에 연결하지 못했어요: {e}\n"
                           "OBS가 켜져 있는지, OBS 메뉴 [도구 → WebSocket 서버 설정]에서 서버가 켜져 있는지, "
                           "포트가 같은지 확인해 주세요.")
        try:
            self._identify(load_password() if password is None else password)
        except AppError:
            self.close()
            raise
        except Exception as e:
            self.close()
            raise AppError(f"OBS WebSocket에 연결하는 중에 문제가 생겼어요: {e}")

    def _recv(self):
        """(op, d). 서버가 연결을 끊으면 OBSError(종료 코드)."""
        op, data = self.ws.recv_data(control_frame=True)
        if op == self._ws_mod.ABNF.OPCODE_CLOSE:
            code = struct.unpack("!H", data[:2])[0] if len(data) >= 2 else 0
            raise OBSError(f"OBS가 꺼졌거나 연결을 끊었어요 (코드 {code})", code)
        if op not in (self._ws_mod.ABNF.OPCODE_TEXT, self._ws_mod.ABNF.OPCODE_BINARY):
            return None, None
        m = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        return m.get("op"), m.get("d") or {}

    def _identify(self, password):
        op, hello = self._recv()
        if op != 0:
            raise AppError("OBS WebSocket이 예상과 다르게 응답했어요. OBS 28 이상인지 확인해 주세요.")
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}   # 이벤트는 받지 않아요 (가볍게)
        a = hello.get("authentication")
        if a:
            if not password:
                raise AppError("OBS 비밀번호가 필요해요. OBS 메뉴 [도구 → WebSocket 서버 설정 → 연결 정보 표시]에서 "
                               "비밀번호를 복사해 [설정]의 OBS 비밀번호 칸에 넣어 주세요. (OBS WebSocket)")
            ident["authentication"] = auth_string(password, a["salt"], a["challenge"])
        self.ws.send(json.dumps({"op": 1, "d": ident}))
        try:
            while True:
                op, d = self._recv()
                if op == 2:
                    return
        except OBSError as e:
            if len(e.args) > 1 and e.args[1] == 4009:
                raise AppError("OBS 비밀번호가 맞지 않아요. OBS 메뉴 [도구 → WebSocket 서버 설정 → 연결 정보 표시]의 "
                               "비밀번호를 다시 복사해 넣어 주세요. (OBS WebSocket)")
            raise AppError(f"OBS WebSocket 연결이 끊겼어요: {e.args[0]}")

    def request(self, rtype, data=None, timeout=3.0):
        rid = uuid.uuid4().hex[:12]
        msg = {"op": 6, "d": {"requestType": rtype, "requestId": rid}}
        if data is not None:
            msg["d"]["requestData"] = data
        self.ws.settimeout(timeout)
        self.ws.send(json.dumps(msg))
        while True:
            op, d = self._recv()
            if op == 7 and d.get("requestId") == rid:
                break
        st = d.get("requestStatus") or {}
        if not st.get("result"):
            raise OBSError(st.get("comment") or f"요청 실패 (코드 {st.get('code')})", st.get("code"))
        return d.get("responseData") or {}

    def sources(self):
        """스크린샷을 받을 수 있는 이름들: 장면 + 소스."""
        out = []
        for s in self.request("GetSceneList").get("scenes", []):
            n = s.get("sceneName")
            if n and n not in out:
                out.append(n)
        for s in self.request("GetInputList").get("inputs", []):
            n = s.get("inputName")
            if n and n not in out:
                out.append(n)
        return out

    def screenshot(self, source, width=320, quality=70):
        """JPG 바이트. OBS가 화면을 줄인 뒤 보내서 가벼워요."""
        try:
            d = self.request("GetSourceScreenshot", {"sourceName": source, "imageFormat": "jpg",
                                                     "imageWidth": max(8, min(int(width), 4096)),
                                                     "imageCompressionQuality": int(quality)})
        except OBSError as e:
            if len(e.args) > 1 and e.args[1] == 600:
                raise AppError(f"OBS에서 소스 ‘{source}’를 찾지 못했어요. [설정]에서 [OBS 소스 목록 불러오기]로 "
                               "다시 골라 주세요.")
            raise
        img = d.get("imageData") or ""
        if img.startswith("data:"):          # "data:image/jpg;base64,...." 모양으로 올 때
            img = img.split(",", 1)[1]
        return base64.b64decode(img)

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def decode_jpg(data):
    import cv2
    import numpy as np
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def obs_check(ocfg, password=None):
    """[설정]의 연결 확인: 소스 목록과, 소스를 골랐으면 한 장 받는 데 걸린 시간."""
    c = OBSClient(ocfg, password)
    try:
        out = {"sources": c.sources(), "ms": None, "size": None}
        src = (ocfg.get("source") or "").strip()
        if src:
            t0 = time.monotonic()
            img = decode_jpg(c.screenshot(src, ocfg.get("width", 320)))
            out["ms"] = (time.monotonic() - t0) * 1000
            out["size"] = (img.shape[1], img.shape[0]) if img is not None else None
        return out
    finally:
        c.close()


# ----------------------------------------------------------------------------
# 백그라운드에서 화면 받기
# ----------------------------------------------------------------------------
class OBSFrames:
    """정해진 간격으로 OBS 화면을 받아 마지막 한 장을 들고 있어요. 실패해도 멈추지 않고 가끔 다시 연결해요."""

    def __init__(self, cfg):
        oc = cfg.get("obs") or {}
        self.ocfg = dict(oc)
        self.source = (oc.get("source") or "").strip()
        self.width = int(oc.get("width", 320))
        self.base = 1.0 / max(0.2, min(float(oc.get("fps", 2)), 10.0))
        self.interval = self.base
        self.retry = max(0.2, float(oc.get("retry_sec", 5.0)))
        self.password = load_password()
        self.lock = threading.Lock()
        self.frame, self.frame_t = None, 0.0
        self.times = []
        self.count = 0
        self._stop = threading.Event()
        self._warned = self._slow_warned = False
        OBS_STATE.clear()
        OBS_STATE.update(enabled=True, source=self.source, connected=False, avg_ms=None,
                         interval=round(self.interval, 2), frames=0, error="")
        self.thread = threading.Thread(target=self._run, name="OBSFrames", daemon=True)
        self.thread.start()

    def latest(self, max_age=3.0):
        with self.lock:
            if self.frame is not None and time.monotonic() - self.frame_t <= max_age:
                return self.frame
        return None

    def _run(self):
        client = None
        while not self._stop.is_set():
            if client is None:
                try:
                    client = OBSClient(self.ocfg, self.password)
                    OBS_STATE.update(connected=True, error="")
                    if self._warned:
                        log("[OBS] 다시 연결됐어요. OBS 화면을 미리보기에 써요.")
                    self._warned = False
                except Exception as e:
                    self._fail(str(e).split("\n")[0])
                    self._stop.wait(self.retry)
                    continue
            t0 = time.monotonic()
            try:
                img = decode_jpg(client.screenshot(self.source, self.width))
            except Exception as e:
                client.close(); client = None
                OBS_STATE.update(connected=False)
                self._fail(str(e).split("\n")[0])
                self._stop.wait(self.retry)
                continue
            dt = time.monotonic() - t0
            if img is not None:
                with self.lock:
                    self.frame, self.frame_t = img, time.monotonic()
            self._pace(dt)
            self._stop.wait(max(0.0, self.interval - dt))
        if client:
            client.close()

    def _pace(self, dt):
        """응답 시간을 보고 간격을 정해요: 느리면 늘리고, 빨라지면 원래 간격으로 천천히 돌아가요."""
        self.count += 1
        self.times = (self.times + [dt])[-20:]
        avg = sum(self.times) / len(self.times)
        if dt > SLOW_SEC:
            new = min(MAX_INTERVAL, self.interval * 1.5)
            if new > self.interval and not self._slow_warned:
                log(f"[OBS] OBS 응답이 느려서({dt * 1000:.0f}ms) 화면 받는 간격을 늘렸어요. 방송에 부담을 주지 않으려는 거예요.")
                self._slow_warned = True
            self.interval = new
        elif dt < SLOW_SEC / 2 and self.interval > self.base:
            self.interval = max(self.base, self.interval / 1.5)
        if self.count == 20:
            log(f"[OBS] 화면 받기 평균 {avg * 1000:.0f}ms, {1 / self.interval:.1f}장/초 (소스 ‘{self.source}’)")
        OBS_STATE.update(avg_ms=round(avg * 1000), interval=round(self.interval, 2), frames=self.count)

    def _fail(self, msg):
        OBS_STATE.update(error=msg)
        if not self._warned:
            log(f"[경고] OBS 화면을 받지 못해서 얼굴 그림으로 보여 줘요: {msg}")
            self._warned = True

    def close(self):
        self._stop.set()
        self.thread.join(3.0)
        OBS_STATE.update(connected=False)
