"""입력 소스 고르기."""
from .vbridger import VBridgerSource
from .vts import VTSSource
from .webcam import WebcamSource


SOURCES = {"webcam": WebcamSource, "vts": VTSSource, "vbridger": VBridgerSource}
SOURCE_FACTORY = None  # 테스트에서 가짜 입력을 끼우기 위한 자리


def open_source(cfg, names=None):
    kind = cfg["input"]["source"]
    if SOURCE_FACTORY:
        return SOURCE_FACTORY(cfg, names)
    return SOURCES[kind](cfg, names)
