"""
VTS Auto Expression — 코어 입구

실제 코드는 vface 패키지에 기능별로 나뉘어 있어요. 이 파일은 CLI·GUI·테스트가 예전처럼
`import vts_core as core` 하나로 쓸 수 있게 모아 주는 입구예요.

  vface/paths.py        버전, 경로, 입력 소스별 데이터 폴더
  vface/logs.py         로그, 파일 로그, 콘솔 인코딩, AppError
  vface/config.py       config.json 기본값·읽기·저장
  vface/features.py     입력값 이름, 0.5초 시간 창 특징
  vface/vts_api.py      VTube Studio API 클라이언트
  vface/vts_check.py    VTS 상태 확인 (마법사·목록 보기)
  vface/inputs/         입력: webcam.py · vts.py · vbridger.py · glyph.py(얼굴 그림)
  vface/samples.py      학습 데이터 파일
  vface/training.py     학습·모델
  vface/triggers.py     표정 on/off 판단
  vface/motions.py      꼬리·귀 파라미터 제어
  vface/actions.py      VTS 명령 실행, 수동 조작 감지
  vface/hotkeys.py      전역 단축키
  vface/streams.py      방송 녹화 저장
  vface/sessions.py     녹화·방송 녹화·실행 세션
  vface/mining.py       방송 녹화에서 표정 후보 찾기
  vface/diagnostics.py  문제 보고용 정보
  vface/obs.py          OBS 화면 받기 (미리보기·방송 녹화 썸네일용)

입력(VTS 트래킹 · VBridger · 웹캠) → 0.5초 시간 창 → 표정별 독립 분류기
  ├→ 그룹별 오발동 방지 → 표정/핫키 on/off   (수동 조작 감지 시 그 그룹은 양보)
  └→ 모션 엔진 → 파라미터 연속 제어
방송 녹화 → 에피소드 → 후보·새 패턴 → 검토 페이지 → 학습 데이터 추가
"""
import sys
import types

from vface import paths as _paths, inputs as _inputs
from vface.paths import *                     # noqa: F401,F403
from vface.logs import *                      # noqa: F401,F403
from vface.logs import _recent                # noqa: F401  (테스트에서 로그 비우기)
from vface.config import *                    # noqa: F401,F403
from vface.features import *                  # noqa: F401,F403
from vface.vts_api import *                   # noqa: F401,F403
from vface.inputs import *                    # noqa: F401,F403
from vface.inputs.webcam import *             # noqa: F401,F403
from vface.inputs.vts import *                # noqa: F401,F403
from vface.inputs.vbridger import *           # noqa: F401,F403
from vface.inputs.glyph import *              # noqa: F401,F403
from vface.samples import *                   # noqa: F401,F403
from vface.training import *                  # noqa: F401,F403
from vface.triggers import *                  # noqa: F401,F403
from vface.motions import *                   # noqa: F401,F403
from vface.actions import *                   # noqa: F401,F403
from vface.hotkeys import *                   # noqa: F401,F403
from vface.streams import *                   # noqa: F401,F403
from vface.sessions import *                  # noqa: F401,F403
from vface.vts_check import *                 # noqa: F401,F403
from vface.diagnostics import *               # noqa: F401,F403
from vface.mining import *                    # noqa: F401,F403
from vface.obs import *                       # noqa: F401,F403

# 실행 중에 바뀌는 값은 복사해 두지 않고 원래 모듈에서 읽고 써요.
# (예: core.SOURCE는 use_source() 뒤의 값, 테스트의 core.CONFIG_PATH = ...는 vface.paths에 반영)
_LIVE = {n: _paths for n in ("SOURCE", "SRC_DIR", "DATA_PATH", "MODEL_PATH", "STREAMS_DIR", "MINE_DIR",
                             "APPLIED_PATH", "CONFIG_PATH", "DATA_ROOT", "TOKEN_PATH", "FACE_MODEL_PATH",
                             "TEMPLATE_PATH")}
_LIVE["SOURCE_FACTORY"] = _inputs
for _n in _LIVE:
    globals().pop(_n, None)


class _Core(types.ModuleType):
    def __getattr__(self, name):
        if name in _LIVE:
            return getattr(_LIVE[name], name)
        raise AttributeError(f"module 'vts_core' has no attribute {name!r}")

    def __setattr__(self, name, value):
        if name in _LIVE:
            setattr(_LIVE[name], name, value)
        else:
            super().__setattr__(name, value)


sys.modules[__name__].__class__ = _Core
