"""웹캠 입력 (MediaPipe 얼굴 블렌드셰이프)."""
import time
import urllib.request

from .. import paths
from ..features import BLENDSHAPE_NAMES
from ..logs import AppError, log
from ..paths import FACE_MODEL_URL


# ----------------------------------------------------------------------------
# 입력 소스
# ----------------------------------------------------------------------------
def ensure_face_model():
    if paths.FACE_MODEL_PATH.exists():
        return
    paths.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    log("[안내] MediaPipe 얼굴 모델 다운로드 중 (최초 1회, 약 4MB)...")
    try:
        urllib.request.urlretrieve(FACE_MODEL_URL, paths.FACE_MODEL_PATH)
    except Exception as e:
        raise AppError(f"MediaPipe 얼굴 모델을 받지 못했어요: {e}\n"
                       f"인터넷 연결을 확인하거나, 아래 파일을 직접 받아 {paths.FACE_MODEL_PATH} 에 두세요:\n{FACE_MODEL_URL}")


class WebcamSource:
    """웹캠 + MediaPipe → 블렌드셰이프 51개. VTS가 웹캠 트래킹을 쓰는 중이면 카메라가 겹칠 수 있어요."""
    kind = "webcam"

    def __init__(self, cfg, names=None):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        ensure_face_model()
        self.cv2, self.mp = cv2, mp
        opts = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(paths.FACE_MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO, output_face_blendshapes=True, num_faces=1)
        self.landmarker = vision.FaceLandmarker.create_from_options(opts)
        cam = cfg.get("camera", 0)
        self.cap = cv2.VideoCapture(cam)
        if not self.cap.isOpened():
            self.landmarker.close()
            raise AppError(f"카메라 {cam}번을 열 수 없어요. 다른 프로그램(VTS 웹캠 트래킹 등)이 쓰고 있는지, "
                           "설정의 카메라 번호가 맞는지 확인하세요.")
        self.names = list(BLENDSHAPE_NAMES)
        self.t0 = time.monotonic()
        self.last_ts = -1

    def read(self):
        """(표시용 이미지, 값 리스트 or None). 카메라가 끊기면 (None, None)."""
        ok, frame = self.cap.read()
        if not ok:
            return None, None
        rgb = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        ts = max(int((time.monotonic() - self.t0) * 1000), self.last_ts + 1)
        self.last_ts = ts
        res = self.landmarker.detect_for_video(img, ts)
        display = self.cv2.flip(frame, 1)
        if not res.face_blendshapes:
            return display, None
        scores = {c.category_name: c.score for c in res.face_blendshapes[0]}
        return display, [scores.get(n, 0.0) for n in self.names]

    def close(self):
        try:
            self.cap.release()
            self.landmarker.close()
        except Exception:
            pass
