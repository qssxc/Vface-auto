"""윈도우 exe에서 학습 라이브러리(scikit-learn)의 DLL을 먼저 올려 두기.

GUI는 Qt·OpenCV·MediaPipe의 DLL을 먼저 올린 뒤에 학습할 때 scikit-learn을 불러와요. 그러면 PC에 따라
scikit-learn의 vcomp140.dll(병렬 계산용)이 필요한 런타임을 못 찾거나 다른 버전과 엉켜서
"Failed to load dynlib/dll ... vcomp140.dll" 오류가 나요. 명령줄 점검(selftest)은 scikit-learn을 먼저 불러서
같은 PC에서도 통과할 수 있어요. 그래서 프로그램을 시작할 때, 다른 것보다 먼저 이 DLL들을 올려 둬요.
"""
import os
import sys
from pathlib import Path

REPORT = []          # [(이름, 상태)] 문제 보고용


def _dirs(res):
    return [d for d in (res, res / "sklearn" / ".libs", res / "scikit_learn.libs", res / "numpy.libs",
                        res / "numpy" / ".libs") if d.is_dir()]


def preload():
    """exe(윈도우)일 때만 해요. 실패해도 프로그램은 계속 시작하고, 내용은 REPORT와 문제 보고 정보에 남겨요."""
    if not (getattr(sys, "frozen", False) and os.name == "nt") or REPORT:
        return REPORT
    import ctypes
    res = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    dirs = _dirs(res)
    for d in dirs:
        try:
            os.add_dll_directory(str(d))
        except OSError:
            pass
    # 런타임 → scikit-learn 자체 DLL 순서로 (vcomp140이 기대는 것부터)
    order = ["vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll", "concrt140.dll"]
    files = []
    for name in order:
        for d in dirs:
            if (d / name).exists():
                files.append(d / name); break
    for d in dirs[1:]:
        files += sorted(p for p in d.glob("*.dll") if p not in files)
    if not any(p.name.lower() == "vcomp140.dll" for p in files):
        REPORT.append(("vcomp140.dll", "exe 안에 없음"))
    for p in files:
        try:
            ctypes.WinDLL(str(p))
            REPORT.append((str(p.relative_to(res)), "OK"))
        except OSError as e:
            REPORT.append((str(p.relative_to(res)), f"실패: {e}"))
    try:
        import sklearn  # noqa: F401  (scikit-learn이 스스로 DLL을 확인하는 부분까지 먼저)
        REPORT.append(("sklearn", "OK"))
    except Exception as e:
        REPORT.append(("sklearn", f"실패: {str(e).splitlines()[0]}"))
    return REPORT
