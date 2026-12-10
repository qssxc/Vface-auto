"""방송 녹화 저장(frames.csv · 썸네일)과 녹화 목록."""
import csv
import json
import time

from . import paths
from .logs import log


# ----------------------------------------------------------------------------
# 방송 녹화 (레이블 없음)
# ----------------------------------------------------------------------------
STREAM_META = ["frame", "t", "face", "mark"]


class StreamLogger:
    def __init__(self, cfg, names):
        sc = cfg["stream"]
        self.dir = paths.STREAMS_DIR / time.strftime("%Y%m%d_%H%M%S")
        (self.dir / "thumbs").mkdir(parents=True, exist_ok=True)
        self.f = open(self.dir / "frames.csv", "w", newline="", encoding="utf-8")
        self.w = csv.writer(self.f)
        self.w.writerow(STREAM_META + list(names))
        self.n_names = len(names)
        self.thumb_every = 1.0 / max(float(sc["thumb_fps"]), 0.1)
        self.thumb_w = int(sc["thumb_width"])
        self.last_thumb = -1e9
        self.i = 0
        self.marks = 0
        self.pending_mark = False
        self.t0 = time.monotonic()

    def mark(self):
        self.pending_mark = True
        self.marks += 1

    def elapsed_min(self):
        return (time.monotonic() - self.t0) / 60

    def log(self, frame, feat):
        t = time.monotonic() - self.t0
        m = 1 if self.pending_mark else 0
        self.pending_mark = False
        if feat is None:
            self.w.writerow([self.i, f"{t:.3f}", 0, m] + [""] * self.n_names)
        else:
            self.w.writerow([self.i, f"{t:.3f}", 1, m] + [f"{v:.4f}" for v in feat])
        if frame is not None and t - self.last_thumb >= self.thumb_every:
            import cv2
            h, w = frame.shape[:2]
            small = cv2.resize(frame, (self.thumb_w, int(h * self.thumb_w / w)))
            cv2.imwrite(str(self.dir / "thumbs" / f"{self.i}.jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 70])
            self.last_thumb = t
        self.i += 1
        if self.i % 300 == 0:
            self.f.flush()

    def close(self):
        self.f.close()
        meta = {"frames": self.i, "seconds": round(time.monotonic() - self.t0, 1), "marks": self.marks,
                "source": paths.SOURCE}
        (self.dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        log(f"[안내] 방송 녹화 저장: {self.dir.name}  ({meta['seconds'] / 60:.1f}분, 표시 {self.marks}회)")


def list_sessions():
    """[(폴더 이름, 분, 표시 횟수)]"""
    out = []
    if paths.STREAMS_DIR and paths.STREAMS_DIR.exists():
        for p in sorted(paths.STREAMS_DIR.glob("*")):
            if not (p / "frames.csv").exists():
                continue
            meta = {}
            if (p / "meta.json").exists():
                try:
                    meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
                except Exception:
                    pass
            out.append((p.name, round(meta.get("seconds", 0) / 60, 1), meta.get("marks", 0)))
    return out
