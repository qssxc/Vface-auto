"""감지 확률 → 표정 on/off (그룹별 하나, 히스테리시스, 수동 조작 양보)."""
import time


# ----------------------------------------------------------------------------
# 감지 → on/off 판단 (그룹별, 오발동 방지)
# ----------------------------------------------------------------------------
class TriggerEngine:
    """그룹마다 하나만 켜짐, 히스테리시스·연속 프레임·최소 유지 시간. blocked 그룹은 건너뜀."""

    def __init__(self, label_groups, det):
        self.groups = {}
        for lab, g in label_groups.items():
            self.groups.setdefault(g, []).append(lab)
        self.labels = list(label_groups)
        self.on_th, self.off_th = det["on_threshold"], det["off_threshold"]
        self.hold = det["hold_frames"]
        self.min_active = det["min_active_sec"]
        self.alpha = det["smoothing"]
        self.probs = {l: 0.0 for l in self.labels}
        self.active = {g: None for g in self.groups}
        self.since = {g: 0.0 for g in self.groups}
        self.off_count = {g: 0 for g in self.groups}
        self.on_count = {l: 0 for l in self.labels}

    def group_of(self, label):
        for g, m in self.groups.items():
            if label in m:
                return g
        return None

    def active_labels(self):
        return [l for l in self.active.values() if l]

    def update(self, raw, now=None, blocked=()):
        now = time.monotonic() if now is None else now
        raw = raw or {}
        a = self.alpha
        for l in self.labels:
            self.probs[l] = a * raw.get(l, 0.0) + (1 - a) * self.probs[l]
        events = []
        for g, members in self.groups.items():
            if g in blocked:
                for l in members:
                    self.on_count[l] = 0
                continue
            cur = self.active[g]
            if cur is None:
                for l in members:
                    self.on_count[l] = self.on_count[l] + 1 if self.probs[l] >= self.on_th else 0
                ready = [l for l in members if self.on_count[l] >= self.hold]
                if ready:
                    best = max(ready, key=lambda l: self.probs[l])
                    self.active[g], self.since[g], self.off_count[g] = best, now, 0
                    for l in members:
                        self.on_count[l] = 0
                    events.append(("on", best))
            else:
                self.off_count[g] = self.off_count[g] + 1 if self.probs[cur] < self.off_th else 0
                if self.off_count[g] >= self.hold and now - self.since[g] >= self.min_active:
                    self.active[g] = None
                    events.append(("off", cur))
        return events

    def forget(self, g):
        """명령 없이 '켜져 있음' 기록만 지움 (사용자가 직접 바꾼 경우)."""
        self.active[g] = None
        for l in self.groups.get(g, []):
            self.on_count[l] = 0

    def release_all(self):
        out = [("off", l) for l in self.active_labels()]
        self.active = {g: None for g in self.groups}
        return out
