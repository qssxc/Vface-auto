"""종료할 때 백그라운드 작업이 남아 있어도 강제 종료되지 않는지 (GitHub Actions에서 'QThread: Destroyed while thread is still running')"""
import os, subprocess, sys, json, tempfile, shutil, time
from pathlib import Path
root = Path(__file__).resolve().parents[1]
RUNNER = r'''
import sys, time, os
sys.path.insert(0, {root!r})
import vts_core as core
def slow_check(cfg):            # VTS가 없는 컴퓨터에서 연결 시도가 오래 걸리는 상황
    time.sleep({delay})
    raise core.AppError("VTube Studio에 연결할 수 없어요")
core.check_vts = slow_check
import vts_auto_gui as G
from gui_common import running_threads
orig = G.MainWindow.shutdown
def spy(self):
    if not getattr(self, "_down", False):
        core.log(f"[테스트] 종료 시작 시점에 돌고 있는 작업: {{len(running_threads())}}개")
    return orig(self)
G.MainWindow.shutdown = spy
sys.exit(G.main())
'''
for delay, expect in ((5, "작업이 곧 끝남 → 기다렸다가 정상 종료"), (30, "안 끝나는 작업 → 기다리지 않고 안전 종료")):
    tmp = Path(tempfile.mkdtemp())
    for f in ("vts_core.py", "vts_auto_gui.py", "gui_common.py", "gui_theme.py", "gui_mini.py", "wizard.py", "editor.py", "review_template.html"):
        shutil.copy(root / f, tmp / f)
    shutil.copytree(root / "vface", tmp / "vface", ignore=shutil.ignore_patterns("__pycache__"))
    sys.path.insert(0, str(root)); import vts_core
    c = json.loads(json.dumps(vts_core.DEFAULT_CONFIG)); c["setup_done"] = True; c["hotkeys"]["enabled"] = False
    (tmp / "config.json").write_text(json.dumps(c), encoding="utf-8")
    (tmp / "run.py").write_text(RUNNER.format(root=str(tmp), delay=delay), encoding="utf-8")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", VTSAUTO_SMOKE_SCREENSHOT=str(tmp / "s.png"))
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "run.py"], cwd=tmp, env=env, capture_output=True, timeout=90)
    logtxt = "".join(p.read_text(encoding="utf-8") for p in (tmp / "data" / "logs").glob("*.log"))
    lines = [l.split("  ", 1)[1] for l in logtxt.splitlines() if "[테스트]" in l or "[종료]" in l]
    print(f"[{expect}] exit={r.returncode}, {time.monotonic() - t0:.0f}초")
    for l in lines: print("    ", l)
    assert r.returncode == 0 and "QThread: Destroyed" not in logtxt + r.stderr.decode("utf-8", "replace"), r.stderr[-500:]
print("OK")
