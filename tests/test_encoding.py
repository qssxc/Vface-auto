"""영어 윈도우처럼 한글을 못 쓰는 출력(cp1252·파이프)에서도 멈추지 않는지 (GitHub Actions에서 실제로 났던 오류)"""
import os, subprocess, sys, shutil, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp())
for f in ("vts_core.py", "vts_auto_expr.py", "review_template.html"):
    shutil.copy(root / f, tmp / f)
shutil.copytree(root / "vface", tmp / "vface", ignore=shutil.ignore_patterns("__pycache__"))  # config.json 없이 = 처음 받은 사람
env = dict(os.environ, PYTHONIOENCODING="cp1252")
r = subprocess.run([sys.executable, "vts_auto_expr.py", "train"], cwd=tmp, env=env, capture_output=True)
out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
assert "UnicodeEncodeError" not in out, out
assert "녹화 데이터가 없어요" in out, out          # 정상적인 안내 오류까지 한글로 나와야 함
assert (tmp / "config.json").exists()
print("OK: cp1252 출력에서도 멈추지 않고 한글 안내가 나와요 (exit", r.returncode, ")")
