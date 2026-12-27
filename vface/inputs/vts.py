"""VTube Studio 트래킹 입력 (VTS 기본 입력 파라미터)."""
import time

from ..logs import AppError, log
from ..vts_api import VTSClient
from .glyph import draw_face_glyph


def face_inputs(defaults, cfg):
    """VTS 기본 입력 이름 중 배우는 값만 골라요 (마우스·손·얼굴 위치는 표정이 아니라서 빼요)."""
    excl = tuple(cfg["input"].get("vts_exclude_prefixes", []))
    return [n for n in defaults if not n.startswith(excl)]


class VTSSource:
    """VTube Studio가 이미 하고 있는 트래킹 값을 API로 받아와요 (웹캠·아이폰·안드로이드 무엇이든).
    카메라를 따로 열지 않아서 VTS와 충돌하지 않아요. 화면에는 값으로 그린 얼굴 그림이 나와요."""
    kind = "vts"
    why = ""        # '얼굴 없음'인 까닭과 할 일. 알 때만 넣어요 (녹화·실행 화면에 보여 줘요)

    def __init__(self, cfg, names=None):
        self.client = VTSClient(cfg["vts"], role="입력")
        self.client.authenticate()
        self.interval = 1.0 / max(1.0, min(float(cfg["input"].get("vts_fps", 30)), 50.0))
        self.last = 0.0
        avail = self._fetch()
        if not avail:
            raise AppError("VTS에서 트래킹 값을 받지 못했어요. VTS에 모델이 불러와져 있고 트래킹이 켜져 있는지 확인하세요.")
        self.names = list(names) if names else face_inputs(avail, cfg)
        missing = [n for n in self.names if n not in avail]
        if missing:
            log(f"[경고] VTS에 없는 입력값은 0으로 처리해요: {missing[:8]}{' …' if len(missing) > 8 else ''} "
                "(학습할 때와 트래킹 방식이 바뀌었나요?)")
        self.values = avail

    def _fetch(self):
        d = self.client.request("InputParameterListRequest")
        return {p["name"]: float(p.get("value", 0.0)) for p in d.get("defaultParameters", [])}

    def read(self):
        wait = self.interval - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        try:
            self.values = self._fetch()
            found = bool(self.client.request("FaceFoundRequest").get("found", True))
        except Exception as e:
            log(f"[오류] VTS 입력 연결이 끊겼어요: {e}")
            return None, None
        img = draw_face_glyph(self.values, found)
        if not found:
            return img, None
        return img, [self.values.get(n, 0.0) for n in self.names]

    def close(self):
        self.client.close()
