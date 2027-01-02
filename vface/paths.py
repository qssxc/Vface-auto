"""앱 버전과 경로. 입력 소스별 데이터 폴더(use_source)는 여기서 바뀌어요.
다른 모듈은 항상 paths.이름 으로 읽어요 (바뀐 값을 보도록)."""
import shutil
import sys
from pathlib import Path


APP_VERSION = "0.9.10-beta"
MODEL_VERSION = 4   # 4: 창 길이를 초(window_sec)로도 저장

# ----------------------------------------------------------------------------
# 경로: exe로 묶였을 때는 exe 옆 폴더에 설정·데이터를 둬요
# ----------------------------------------------------------------------------
FROZEN = getattr(sys, "frozen", False)
# 개발 중에는 프로젝트 폴더(vface 패키지의 상위 폴더), exe일 때는 exe가 있는 폴더
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
CONFIG_PATH = APP_DIR / "config.json"
DATA_ROOT = APP_DIR / "data"
TOKEN_PATH = DATA_ROOT / "vts_token.txt"
FACE_MODEL_PATH = DATA_ROOT / "face_landmarker.task"
TEMPLATE_PATH = RES_DIR / "review_template.html"
FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                  "face_landmarker/float16/1/face_landmarker.task")

# 입력 소스별 데이터 폴더 (use_source가 설정)
SOURCE = None
SRC_DIR = DATA_PATH = MODEL_PATH = STREAMS_DIR = MINE_DIR = APPLIED_PATH = None


def use_source(source):
    """입력 소스마다 학습 데이터·모델·방송 녹화를 따로 둬요 (값의 종류가 달라서 섞을 수 없어요).
    고른 폴더에 지금과 섞을 수 없는 예전 VBridger 녹화가 있으면 이름을 바꿔 따로 둬요."""
    global SOURCE, SRC_DIR, DATA_PATH, MODEL_PATH, STREAMS_DIR, MINE_DIR, APPLIED_PATH
    from .inputs import SOURCES          # 순환 import를 피하려고 여기서
    from .logs import AppError
    from .samples import set_aside_old_vbridger
    if source not in SOURCES:
        raise AppError(f"input.source는 {list(SOURCES)} 중 하나여야 해요: {source!r}")
    SOURCE = source
    SRC_DIR = DATA_ROOT / source
    DATA_PATH = SRC_DIR / "samples.csv"
    MODEL_PATH = SRC_DIR / "model.joblib"
    STREAMS_DIR = SRC_DIR / "streams"
    MINE_DIR = SRC_DIR / "mine"
    APPLIED_PATH = MINE_DIR / "applied.json"
    set_aside_old_vbridger()


def migrate_layout():
    """v4 이전(data/ 바로 아래) 데이터는 웹캠 데이터라서 data/webcam/ 으로 옮겨요."""
    from .logs import log
    old = [DATA_ROOT / n for n in ("samples.csv", "model.joblib", "streams", "mine")]
    if not any(p.exists() for p in old):
        return
    dst = DATA_ROOT / "webcam"
    dst.mkdir(parents=True, exist_ok=True)
    for p in old:
        if p.exists() and not (dst / p.name).exists():
            shutil.move(str(p), str(dst / p.name))
    log("[안내] 기존 데이터를 data/webcam/ 으로 옮겼어요 (입력 소스별 폴더 구조).")
