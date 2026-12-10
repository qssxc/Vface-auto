# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 설정: GUI(VTSAutoExpression.exe, 창만) + CLI(vts_auto_cli.exe, 콘솔)를 한 폴더에 만들어요.
#   pyinstaller packaging/vts_auto.spec --noconfirm
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
WIN = sys.platform == "win32"

datas = [(os.path.join(ROOT, "review_template.html"), ".")]
datas += collect_data_files("mediapipe", includes=["**/*.binarypb", "**/*.tflite", "**/*.txt", "**/*.pbtxt"])
binaries = collect_dynamic_libs("mediapipe")
# scikit-learn의 윈도우 DLL(vcomp140.dll 등)은 점(.)으로 시작하는 폴더에 있어서 자동 수집에서 빠질 수 있어요. 직접 넣어요.
import sklearn as _skl
for _sub in ("sklearn/.libs", "scikit_learn.libs"):
    _d = os.path.join(os.path.dirname(os.path.dirname(_skl.__file__)), _sub)
    if os.path.isdir(_d):
        binaries += [(os.path.join(_d, _f), _sub) for _f in os.listdir(_d) if _f.lower().endswith(".dll")]
hidden = (collect_submodules("mediapipe.tasks.python")
          + collect_submodules("sklearn.ensemble") + collect_submodules("sklearn.cluster")
          + collect_submodules("sklearn.neighbors") + collect_submodules("sklearn.metrics")
          + collect_submodules("sklearn.preprocessing")
          + ["sklearn.utils._typedefs", "sklearn.utils._heap", "sklearn.utils._sorting", "sklearn.utils._vector_sentinel",
             "websocket", "joblib"]
          + collect_submodules("vface")      # 코어 패키지 (함수 안에서 늦게 불러오는 모듈 포함)
          + (["pynput.keyboard._win32", "pynput.mouse._win32"] if WIN else
             ["pynput.keyboard._darwin", "pynput.mouse._darwin"] if sys.platform == "darwin" else
             ["pynput.keyboard._xorg", "pynput.mouse._xorg"]))
excludes = ["tkinter", "IPython", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
            "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtBluetooth", "PySide6.QtSql"]


def analysis(script):
    return Analysis([os.path.join(ROOT, script)], pathex=[ROOT], binaries=binaries, datas=datas,
                    hiddenimports=hidden, excludes=excludes, noarchive=False)


a_gui = analysis("vts_auto_gui.py")
a_cli = analysis("vts_auto_expr.py")
exe_gui = EXE(PYZ(a_gui.pure), a_gui.scripts, [], exclude_binaries=True, name="VTSAutoExpression",
              console=False, upx=False)
exe_cli = EXE(PYZ(a_cli.pure), a_cli.scripts, [], exclude_binaries=True, name="vts_auto_cli",
              console=True, upx=False)
coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas, exe_cli, a_cli.binaries, a_cli.datas,
               upx=False, name="VTSAutoExpression")
