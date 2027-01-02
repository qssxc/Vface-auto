"""세션: 녹화·방송 녹화·실행을 한 프레임씩 처리 (CLI와 GUI가 같은 세션을 써요)."""
import csv
import queue
import time

from . import paths
from .actions import ActionRunner, ManualGuard
from .config import trigger_settings
from .features import OnlineWindow, smoothing_alpha
from .hotkeys import GlobalHotkeys
from .inputs import open_source
from .inputs.vbridger import FACE_NAMES, NamesChanged
from .logs import AppError, log
from .motions import MotionEngine, adapt_motions, detected_labels, trigger_labels, validate_motions
from .samples import (delete_samples, migrate_old_csv, put_samples_aside, recorded_names, sample_counts,
                      take_samples_back)
from .streams import StreamLogger
from .training import load_model, predict_all
from .triggers import TriggerEngine
from .vts_api import VTSClient


# ----------------------------------------------------------------------------
# 세션: 카메라/VTS 입력을 한 프레임씩 처리 (CLI 창과 GUI가 같은 세션을 씀)
# ----------------------------------------------------------------------------
class _BaseSession:
    def __init__(self):
        self.cmds = queue.Queue()
        self.closed = False

    def command(self, name, arg=None):
        """스레드 안전: GUI 버튼·전역 단축키가 여기로 명령을 넣어요."""
        self.cmds.put((name, arg))

    def _drain(self):
        out = []
        while True:
            try:
                out.append(self.cmds.get_nowait())
            except queue.Empty:
                return out


def open_to_record(cfg):
    """녹화할 입력을 열어요. 반환: (입력, 화면에 보여 줄 안내 또는 "")
    VBridger 설정이 바뀌어서 지금까지의 녹화를 이어 쓸 수 없으면 그 녹화는 따로 두고 새로 시작해요.
    설정을 되돌렸으면 그때 따로 둔 녹화를 다시 써요."""
    names = recorded_names()
    try:
        src = open_source(cfg, names)
    except NamesChanged:
        names, src = None, open_source(cfg)        # 새 입력이 열린 것을 보고 나서 옮겨요
    if names:
        return src, ""
    try:
        aside = put_samples_aside()
        back = take_samples_back(src.names, getattr(src, "defaults", FACE_NAMES)) if paths.SOURCE == "vbridger" else ""
    except Exception:
        src.close()
        raise
    if aside:
        log(f"[안내] VBridger 설정이 바뀌어서 지금까지의 녹화는 이어 쓸 수 없어요. 지우지 않고 {aside}로 따로 뒀어요. "
            "(설정을 되돌리고 입력을 다시 켜면 이 녹화를 다시 써요)")
    if back:
        log(f"[안내] 지금 VBridger 설정과 맞는 예전 녹화({back})가 있어서 다시 써요.")
        src.close()
        return open_source(cfg, recorded_names()), "지금 VBridger 설정과 맞는 예전 녹화를 다시 불러왔어요."
    return src, ("VBridger 설정이 바뀌어서 다시 녹화해야 해요. 예전 녹화는 지우지 않고 따로 뒀어요." if aside else "")


class RecordSession(_BaseSession):
    """레이블을 정해서 녹화 (시드 데이터)."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.labels = {str(l["key"]): l["name"] for l in cfg["labels"]}
        paths.SRC_DIR.mkdir(parents=True, exist_ok=True)
        migrate_old_csv()
        self.src, self.notice = open_to_record(cfg)
        self.names = self.src.names
        self.counts = sample_counts()
        for n in self.labels.values():
            self.counts.setdefault(n, 0)
        self.next_seg = 1
        new_file = not paths.DATA_PATH.exists()
        if not new_file:
            with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    self.next_seg = max(self.next_seg, int(row["segment"]) + 1)
        self.f = open(paths.DATA_PATH, "a", newline="", encoding="utf-8")
        self.w = csv.writer(self.f)
        if new_file:
            self.w.writerow(["label", "segment"] + list(self.names))
        self.recording, self.seg = None, None

    def start(self, label):
        self.command("start", label)

    def stop(self):
        self.command("stop")

    def step(self):
        for name, arg in self._drain():
            if name == "start":
                self.recording, self.seg = arg, self.next_seg
                self.next_seg += 1
                log(f"녹화 시작: {arg}")
            elif name == "stop":
                if self.recording:
                    log(f"녹화 멈춤: {self.recording} (지금까지 {self.counts.get(self.recording, 0)}개)")
                self.recording = None
            elif name == "discard":
                if self.recording == arg:
                    self.recording = None
                self.f.close()
                n = delete_samples([arg])
                self.counts[arg] = 0
                self.f = open(paths.DATA_PATH, "a", newline="", encoding="utf-8")
                self.w = csv.writer(self.f)
                log(f"'{arg}' 녹화 {n}개를 지웠어요.")
        img, feat = self.src.read()
        if img is None:
            return None
        if getattr(self.src, "changed", False):       # 켜 둔 사이 VBridger 설정이 바뀜 → 다시 켤 때 open_to_record가 정리해요
            log("[안내] 녹화 입력을 껐어요. 입력을 다시 켜면 지금 VBridger 설정으로 새로 녹화할 수 있어요.")
            return None
        if self.recording and feat is not None:
            self.w.writerow([self.recording, self.seg] + [f"{v:.5f}" for v in feat])
            self.counts[self.recording] = self.counts.get(self.recording, 0) + 1
        return {"image": img, "face": feat is not None, "why": getattr(self.src, "why", ""), "recording": self.recording,
                "counts": dict(self.counts), "notice": self.notice}

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.f.close()
        self.src.close()


class StreamSession(_BaseSession):
    """레이블 없이 방송 녹화."""

    def __init__(self, cfg, hotkeys=True):
        super().__init__()
        self.src = open_source(cfg, recorded_names())
        self.logger = StreamLogger(cfg, self.src.names)
        self.hk = GlobalHotkeys(cfg, self.cmds, actions=("mark",)) if hotkeys else None

    def step(self):
        for name, arg in self._drain():
            if name == "mark" or (name == "hotkey" and arg == "mark"):
                self.logger.mark()
                log(f"{time.strftime('%H:%M:%S')}  ★ 표시")
        img, feat = self.src.read()
        if img is None:
            return None
        self.logger.log(img, feat)
        return {"image": img, "face": feat is not None, "why": getattr(self.src, "why", ""),
                "minutes": self.logger.elapsed_min(), "marks": self.logger.marks}

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.hk:
            self.hk.stop()
        self.logger.close()
        self.src.close()


class LiveSession(_BaseSession):
    """실시간 감지 + VTS 연동 (표정 on/off, 파라미터, 수동 조작 감지, 전역 단축키, 방송 녹화)."""

    def __init__(self, cfg, dry_run=False, params_only=False, log_stream=False, hotkeys=True):
        super().__init__()
        self.cfg = cfg
        bundle = load_model()
        self.dets = bundle["detectors"]
        self.names = bundle["features"]
        motions, notes = adapt_motions(cfg.get("motions", []), paths.SOURCE, self.names)
        for n in notes:
            log(f"[안내] {n}")
        if notes:
            cfg = dict(cfg, motions=motions)
            self.cfg = cfg
        validate_motions(cfg, self.names)
        # 표정 on/off를 꺼 두고 시작해도 실행 중에 켤 수 있게 그룹은 항상 만들어요 (triggers_enabled는 시작 상태)
        self.trig = [l for l in trigger_labels(dict(cfg, triggers_enabled=True)) if l in self.dets.labels]
        groups = {l["name"]: l["group"] for l in cfg["labels"] if l["name"] in self.trig}
        missing = [l for l in detected_labels(cfg) if l not in self.dets.labels]
        if missing:
            log(f"[경고] 학습되지 않은 레이블은 감지되지 않아요: {missing}  (녹화 후 학습을 다시 하세요)")
        self.motions = MotionEngine(cfg.get("motions", []))
        self.pranges = self.motions.ranges()
        if not groups and not self.pranges:
            raise AppError("켜고 끌 표정도, 움직일 파라미터(motions)도 없어요. 설정을 확인하세요.")
        self.dry = bool(dry_run)          # 연습: VTS에 연결하지 않고 막대만
        self.triggers_on = bool(groups) and not params_only and bool(cfg.get("triggers_enabled", True))
        self.engine = TriggerEngine(groups, cfg["detection"], trigger_settings(cfg))
        self.window = OnlineWindow(bundle["window_sec"])
        self.src = None
        self.vts = None
        self.hk = None
        self.logger = None
        try:
            # 그냥 실행할 때는 OBS 화면을 받지 않아요 (방송 부담 줄이기). 방송 녹화를 같이 하거나 use_in_run이면 받아요.
            self.src = open_source(cfg, self.names,
                                   preview=bool(log_stream or (cfg.get("obs") or {}).get("use_in_run")))
            if not dry_run:
                self.vts = VTSClient(cfg["vts"], role="제어")
                self.vts.authenticate()
                for p, (lo, hi, dv) in self.pranges.items():
                    try:
                        self.vts.create_parameter(p, lo, hi, dv)
                    except Exception as e:
                        log(f"[경고] VTS 파라미터 '{p}' 생성 실패: {e}")
                if self.pranges:
                    log(f"[안내] VTS 파라미터 준비: {', '.join(self.pranges)}  "
                        "(VTS 모델 설정에서 꼬리/귀 파라미터의 입력으로 연결하세요)")
            self.hk = GlobalHotkeys(cfg, self.cmds) if hotkeys else None
            self.runner = ActionRunner(cfg, self.vts) if groups else None
            self.guard = None
            if self.vts and self.runner and cfg["manual"].get("enabled", True):
                self.guard = ManualGuard(cfg, self.vts, self.runner, self.engine, self.hk)
                self.runner.guard = self.guard
            self.logger = StreamLogger(cfg, self.names) if log_stream else None
        except Exception:
            self.close()
            raise
        self.disp = {l: 0.0 for l in self.dets.labels}
        self.paused = False
        self.inject_err = 0
        self.last = time.monotonic()
        self.fps = 0.0
        mode = "파라미터만" if not self.triggers_on else ("on/off + 파라미터" if self.pranges else "on/off")
        log(f"실행 시작 [{mode}]  입력: {paths.SOURCE}" + ("  (VTS 연결 없이 테스트)" if dry_run else "")
            + ("  (방송 녹화 중)" if self.logger else ""))

    # ---- 명령
    def _handle(self, name, arg):
        act = arg if name == "hotkey" else name
        if act == "pause":
            self.paused = not self.paused
            log(f"{time.strftime('%H:%M:%S')}  {'⏸ 일시정지' if self.paused else '▶ 재개'}")
            if self.paused:
                self._release_all()
        elif act == "mark":
            if self.logger:
                self.logger.mark()
                log(f"{time.strftime('%H:%M:%S')}  ★ 표시")
        elif act == "release_all":
            self._release_all()
            if self.guard:
                self.guard.block_all()
            log(f"{time.strftime('%H:%M:%S')}  ■ 모두 끄기" + (f" ({self.cfg['manual']['hold_sec']}초 동안 자동 켜짐 멈춤)" if self.guard else ""))
        elif act == "toggle_triggers":
            if not self.engine.groups:
                log("[안내] on/off할 표정이 없어서 전환할 게 없어요.")
                return
            self.triggers_on = not self.triggers_on
            if not self.triggers_on:
                self._release_all()
            log(f"{time.strftime('%H:%M:%S')}  표정 on/off {'켬' if self.triggers_on else '끔 (파라미터만)'}")

    def _release_all(self):
        for ev in self.engine.release_all():
            if self.runner:
                self.runner.fire(*ev)

    # ---- 한 프레임
    def step(self):
        for name, arg in self._drain():
            self._handle(name, arg)
        img, feat = self.src.read()
        if img is None:
            return None
        now = time.monotonic()
        dt, self.last = min(max(now - self.last, 1e-3), 0.2), now
        self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)
        if self.logger:
            self.logger.log(img, feat)
        if feat is None:
            self.window.clear()
            raw, inputs = None, {}
        else:
            raw = predict_all(self.dets, self.window.push(feat, now))
            inputs = dict(zip(self.names, feat))
        a = smoothing_alpha(float(self.cfg["detection"]["smoothing_sec"]), dt)
        for l in self.disp:
            self.disp[l] = a * (raw or {}).get(l, 0.0) + (1 - a) * self.disp[l]

        blocked = {}
        if self.guard:
            self.guard.update(now)
            blocked = self.guard.blocked(now)
        if self.triggers_on and not self.paused:
            for ev in self.engine.update(raw, now, blocked=set(blocked)):
                self.runner.fire(*ev) if self.runner else None
        values = self.motions.update(raw, inputs, dt, active=not self.paused)
        if self.vts and values:
            try:
                self.vts.inject(values)
                self.inject_err = 0
            except Exception as e:
                self.inject_err += 1
                if self.inject_err in (1, 100):
                    log(f"[경고] VTS 파라미터 전송 실패: {e}")
        return {"image": img, "face": feat is not None, "why": getattr(self.src, "why", ""), "probs": dict(self.disp),
                "trigger_probs": dict(self.engine.probs), "groups": {g: list(m) for g, m in self.engine.groups.items()},
                "active": self.engine.active_labels(), "blocked": blocked, "values": values,
                "pranges": self.pranges, "paused": self.paused, "triggers_on": self.triggers_on, "dry": self.dry,
                "logging": self.logger is not None, "marks": self.logger.marks if self.logger else 0,
                "fps": self.fps, "on_threshold": self.cfg["detection"]["on_threshold"],
                "on_thresholds": dict(self.engine.on_th)}

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if getattr(self, "runner", None):
                for ev in self.engine.release_all():
                    self.runner.fire(*ev)
        except Exception:
            pass
        for x in (self.hk,):
            if x:
                x.stop()
        if self.logger:
            self.logger.close()
        if self.src:
            self.src.close()
        if self.vts:
            self.vts.close()
