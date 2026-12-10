"""로그: CLI는 print, GUI는 로그 창. 파일 로그·콘솔 인코딩·사용자용 오류(AppError)."""
import sys
import threading
import time
from collections import deque

from . import paths
from .paths import APP_VERSION


# ----------------------------------------------------------------------------
# 로그·오류: CLI는 print, GUI는 로그 창으로
# ----------------------------------------------------------------------------
class AppError(Exception):
    """사용자에게 보여줄 오류 (CLI는 출력 후 종료, GUI는 알림창)."""


_log_fn = print
_recent = deque(maxlen=400)       # 문제 보고용 최근 로그
_log_file = None
_log_lock = threading.Lock()


def set_log_handler(fn):
    global _log_fn
    _log_fn = fn or print


def log(*parts):
    msg = " ".join(str(p) for p in parts)
    stamp = time.strftime("%H:%M:%S")
    _recent.append(f"{stamp}  {msg}")
    if _log_file:
        with _log_lock:
            try:
                _log_file.write(f"{time.strftime('%Y-%m-%d')} {stamp}  {msg}\n")
                _log_file.flush()
            except Exception:
                pass
    try:
        _log_fn(msg)
    except UnicodeEncodeError:  # 한글을 못 쓰는 콘솔(영어 윈도우·파이프)에서도 멈추지 않게
        try:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            print(msg.encode(enc, "replace").decode(enc, "replace"))
        except Exception:
            pass
    except Exception:
        pass


def fix_console_encoding():
    """콘솔/파이프 출력을 UTF-8로 맞추고, 그래도 못 쓰는 글자는 ?로 바꿔요 (영어 윈도우 등에서 멈춤 방지)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def recent_log(n=200):
    return list(_recent)[-n:]


def log_dir():
    return paths.DATA_ROOT / "logs"


def enable_file_log(keep=10):
    """로그를 data/logs/app_날짜.log 에도 남기고, 예상치 못한 오류(트레이스백)도 기록해요."""
    global _log_file
    import traceback
    d = log_dir()
    d.mkdir(parents=True, exist_ok=True)
    for old in sorted(d.glob("app_*.log"))[:-keep]:
        try:
            old.unlink()
        except Exception:
            pass
    if _log_file:
        return d
    _log_file = open(d / f"app_{time.strftime('%Y%m%d')}.log", "a", encoding="utf-8")
    _log_file.write(f"\n===== 시작 {time.strftime('%Y-%m-%d %H:%M:%S')}  v{APP_VERSION} =====\n")
    _log_file.flush()
    try:  # 프로그램이 통째로 죽는 경우(강제 종료)에도 마지막 호출 위치를 로그에 남겨요
        import faulthandler
        faulthandler.enable(file=_log_file, all_threads=True)
    except Exception:
        pass
    prev = sys.excepthook
    busy = threading.local()

    def hook(t, v, tb):
        # 로그를 남기다가 또 오류가 나면(예: GUI 로그 창 오류) 다시 log()를 부르지 않아요.
        # 안 그러면 오류 → 로그 → 오류가 끝없이 돌아서 프로그램이 통째로 죽어요(스택 오버플로).
        if getattr(busy, "on", False):
            try:
                _log_file.write("[예상치 못한 오류 · 로그 중 다시 발생]\n" + "".join(traceback.format_exception(t, v, tb)))
                _log_file.flush()
            except Exception:
                pass
            return
        busy.on = True
        try:
            log("[예상치 못한 오류]\n" + "".join(traceback.format_exception(t, v, tb)))
        except Exception:
            pass
        finally:
            busy.on = False
        try:
            prev(t, v, tb)
        except Exception:
            pass
    sys.excepthook = hook

    def thook(args):
        try:
            log(f"[예상치 못한 오류 · 스레드 {args.thread.name if args.thread else '?'}]\n"
                + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass
    threading.excepthook = thook
    return d
