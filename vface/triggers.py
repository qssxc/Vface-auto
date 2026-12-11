"""감지 확률 → 표정 on/off (그룹별 하나, 히스테리시스, 쿨다운, 수동 조작 양보). 시간은 모두 초 단위."""
import time

from .features import smoothing_alpha

FIRST_DT = 1 / 30      # 첫 프레임은 30fps로 가정
MAX_DT = 0.25          # 잠깐 멈췄다 돌아와도 한 번에 너무 많이 세지 않게
EPS = 1e-6


# ----------------------------------------------------------------------------
# 감지 → on/off 판단 (그룹별, 오발동 방지)
# ----------------------------------------------------------------------------
class TriggerEngine:
    """그룹마다 하나만 켜짐. 표정마다 켜짐/꺼짐 기준·쿨다운을 따로 둘 수 있어요.
    hold_sec 동안 계속 기준을 넘어야 켜지고/꺼지고, 최소 min_active_sec는 유지. blocked 그룹은 건너뜀."""

    def __init__(self, label_groups, det, per_label=None):
        self.groups = {}
        for lab, g in label_groups.items():
            self.groups.setdefault(g, []).append(lab)
        self.labels = list(label_groups)
        per_label = per_label or {}

        def get(l, k):
            return float(per_label.get(l, {}).get(k, det.get(k, 0.0)))
        self.on_th = {l: get(l, "on_threshold") for l in self.labels}
        self.off_th = {l: get(l, "off_threshold") for l in self.labels}
        self.cooldown = {l: get(l, "cooldown_sec") for l in self.labels}
        self.hold = float(det.get("hold_sec", 0.2))
        self.min_active = float(det["min_active_sec"])
        self.tau = float(det.get("smoothing_sec", 0.05))
        self.probs = {l: 0.0 for l in self.labels}
        self.active = {g: None for g in self.groups}
        self.since = {g: 0.0 for g in self.groups}
        self.off_time = {g: 0.0 for g in self.groups}
        self.on_time = {l: 0.0 for l in self.labels}
        self.last_off = {l: -1e18 for l in self.labels}
        self.last_now = None

    def group_of(self, label):
        for g, m in self.groups.items():
            if label in m:
                return g
        return None

    def active_labels(self):
        return [l for l in self.active.values() if l]

    def cooling(self, label, now):
        return now - self.last_off[label] < self.cooldown[label]

    def update(self, raw, now=None, blocked=()):
        now = time.monotonic() if now is None else now
        dt = FIRST_DT if self.last_now is None else min(max(now - self.last_now, 0.0), MAX_DT)
        self.last_now = now
        raw = raw or {}
        a = smoothing_alpha(self.tau, dt)
        for l in self.labels:
            self.probs[l] = a * raw.get(l, 0.0) + (1 - a) * self.probs[l]
        events = []
        for g, members in self.groups.items():
            if g in blocked:
                for l in members:
                    self.on_time[l] = 0.0
                continue
            cur = self.active[g]
            if cur is None:
                for l in members:
                    ok = self.probs[l] >= self.on_th[l] and not self.cooling(l, now)
                    self.on_time[l] = self.on_time[l] + self._credit(self.on_time[l], dt) if ok else 0.0
                ready = [l for l in members if self.on_time[l] >= self.hold - EPS]
                if ready:
                    best = max(ready, key=lambda l: self.probs[l])
                    self.active[g], self.since[g], self.off_time[g] = best, now, 0.0
                    for l in members:
                        self.on_time[l] = 0.0
                    events.append(("on", best))
            else:
                low = self.probs[cur] < self.off_th[cur]
                self.off_time[g] = self.off_time[g] + self._credit(self.off_time[g], dt) if low else 0.0
                if self.off_time[g] >= self.hold - EPS and now - self.since[g] >= self.min_active:
                    self.active[g] = None
                    self.last_off[cur] = now
                    events.append(("off", cur))
        return events

    @staticmethod
    def _credit(acc, dt):
        """기준을 처음 넘은 프레임은 한 프레임(1/30초)만큼만 쳐요. 느린 입력에서 '언제 넘었는지' 모르는 시간을
        통째로 세면 너무 빨리 켜지거든요. 그다음부터는 실제 흐른 시간을 더해요."""
        return dt if acc > 0 else min(dt, FIRST_DT)

    def forget(self, g):
        """명령 없이 '켜져 있음' 기록만 지움 (사용자가 직접 바꾼 경우)."""
        self.active[g] = None
        for l in self.groups.get(g, []):
            self.on_time[l] = 0.0

    def release_all(self):
        out = [("off", l) for l in self.active_labels()]
        self.active = {g: None for g in self.groups}
        return out
