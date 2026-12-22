"""입력 소스 고르기."""
from .vbridger import VBridgerSource
from .vts import VTSSource
from .webcam import WebcamSource


SOURCES = {"webcam": WebcamSource, "vts": VTSSource, "vbridger": VBridgerSource}
SOURCE_FACTORY = None  # 테스트에서 가짜 입력을 끼우기 위한 자리


class OBSPreviewSource:
    """입력값은 그대로 두고, 화면(미리보기·썸네일)만 OBS에서 받은 화면으로 바꿔요.
    OBS 화면이 아직 없거나 끊기면 원래 화면(얼굴 그림)을 보여 줘요."""

    def __init__(self, src, frames):
        self.src, self.frames = src, frames
        self.names = src.names

    def read(self):
        img, feat = self.src.read()
        if img is None:
            return None, None
        frame = self.frames.latest()
        return (frame if frame is not None else img), feat

    def close(self):
        try:
            self.frames.close()
        finally:
            self.src.close()

    def __getattr__(self, name):          # 그 밖의 것(client 등)은 원래 입력에 물어봐요
        return getattr(self.src, name)


def wants_obs(cfg):
    oc = cfg.get("obs") or {}
    return bool(oc.get("enabled") and (oc.get("source") or "").strip() and cfg["input"]["source"] != "webcam")


def open_source(cfg, names=None, preview=True):
    """preview=True면 OBS 설정이 켜져 있을 때 화면을 OBS에서 받아요 (웹캠 입력은 이미 실제 화면이라 그대로)."""
    kind = cfg["input"]["source"]
    src = SOURCE_FACTORY(cfg, names) if SOURCE_FACTORY else SOURCES[kind](cfg, names)
    if preview and wants_obs(cfg):
        from ..obs import OBSFrames
        try:
            return OBSPreviewSource(src, OBSFrames(cfg))
        except Exception:
            src.close()
            raise
    return src
