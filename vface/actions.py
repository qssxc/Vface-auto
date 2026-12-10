"""레이블 on/off → VTS 명령, 수동 조작 감지(ManualGuard)."""
import time

from .logs import log


class ActionRunner:
    """레이블 on/off를 VTS 명령으로. guard가 있으면 '도구가 보낸 명령'을 알려줘요."""

    def __init__(self, cfg, vts, guard=None):
        self.vts = vts
        self.guard = guard
        self.actions = {}
        for l in cfg["labels"]:
            a = l.get("action")
            if a:
                self.actions[l["name"]] = a if isinstance(a, list) else [a]
        self.hotkey_ids = {}
        if vts:
            hk = vts.hotkeys()
            by_name = {h["name"]: h["hotkeyID"] for h in hk}
            ids = {h["hotkeyID"] for h in hk}
            files = {e["file"] for e in vts.expressions()}
            for label, acts in self.actions.items():
                for act in acts:
                    if act["type"] == "hotkey":
                        ref = act.get("name") or act.get("id")
                        hid = by_name.get(ref, ref if ref in ids else None)
                        if hid is None:
                            log(f"[경고] '{label}'의 핫키 '{ref}'가 현재 모델에 없어요. [VTS 목록]에서 이름을 확인하세요.")
                        self.hotkey_ids[(label, ref)] = hid
                    elif act["type"] == "expression" and act["file"] not in files:
                        log(f"[경고] '{label}'의 표정 파일 '{act['file']}'이 현재 모델에 없어요.")

    def files_of(self, label):
        return [a["file"] for a in self.actions.get(label, []) if a["type"] == "expression"]

    def hotkeys_of(self, label):
        return [self.hotkey_ids.get((label, a.get("name") or a.get("id")))
                for a in self.actions.get(label, []) if a["type"] == "hotkey"]

    def fire(self, event, label):
        acts = self.actions.get(label)
        if not acts:
            return
        log(f"{time.strftime('%H:%M:%S')}  {'▶ ON ' if event == 'on' else '■ OFF'}  {label}")
        if not self.vts:
            return
        for act in acts:
            try:
                if act["type"] == "expression":
                    if self.guard:
                        self.guard.note_expression(act["file"], event == "on")
                    self.vts.set_expression(act["file"], event == "on", act.get("fade", 0.25))
                elif act["type"] == "hotkey":
                    hid = self.hotkey_ids.get((label, act.get("name") or act.get("id")))
                    if hid and (event == "on" or act.get("toggle_off", True)):
                        if self.guard:
                            self.guard.note_hotkey(hid)
                        self.vts.trigger_hotkey(hid)
            except Exception as e:
                log(f"[경고] VTS 명령 실패 ({label}): {e}")


# ----------------------------------------------------------------------------
# 수동 조작 감지: 사용자가 VTS 핫키·표정을 직접 바꾸면 그 그룹은 자동 제어를 잠시 양보해요
# ----------------------------------------------------------------------------
class ManualGuard:
    """
    - VTS 'HotkeyTriggeredEvent'로 사용자가 누른 핫키를 알아채요 (도구가 보낸 건 제외).
    - 표정 상태를 주기적으로 확인해서, 도구가 바꾸지 않은 변화가 있으면 수동 조작으로 봐요.
    - 수동 조작이 있으면: 그 그룹의 자동 표정을 끄고(사용자가 건드린 표정은 그대로), hold_sec 동안 자동 제어 중지.
      사용자가 직접 켠 표정이 켜져 있는 동안은 계속 양보해요.
    """

    def __init__(self, cfg, vts, runner, engine, hotkeys=None):
        mc = cfg["manual"]
        self.vts, self.runner, self.engine, self.hotkeys = vts, runner, engine, hotkeys
        self.hold = float(mc["hold_sec"])
        self.poll_sec = float(mc["poll_sec"])
        self.file_labels, self.hk_labels = {}, {}
        for lab in engine.labels:
            for f in runner.files_of(lab):
                self.file_labels.setdefault(f, []).append(lab)
            for h in runner.hotkeys_of(lab):
                if h:
                    self.hk_labels.setdefault(h, []).append(lab)
        self.expected = {}
        self.our_hotkeys = {}
        self.user_on = set()
        self.blocked_until = {}
        self.last_logged = {}
        self.last_poll = 0.0
        self.events_ok = False
        try:
            vts.subscribe("HotkeyTriggeredEvent")
            self.events_ok = True
        except Exception as e:
            log(f"[안내] VTS 핫키 이벤트를 받을 수 없어요 ({e}). 표정 상태 확인만으로 수동 조작을 감지해요.")
        try:
            for e in vts.expressions():
                if e["file"] in self.file_labels:
                    self.expected[e["file"]] = bool(e.get("active"))
                    if e.get("active"):
                        self.user_on.add(e["file"])
        except Exception:
            pass

    def note_expression(self, file, active):
        self.expected[file] = active
        self.user_on.discard(file)

    def note_hotkey(self, hid):
        self.our_hotkeys[hid] = time.monotonic()

    def _manual(self, labels, why, now):
        groups = {self.engine.group_of(l) for l in labels} - {None}
        for g in groups:
            cur = self.engine.active.get(g)
            if cur and cur not in labels:
                self.runner.fire("off", cur)  # 우리가 켠 다른 표정은 끄고
            self.engine.forget(g)             # 사용자가 건드린 건 그대로 둬요
            self.blocked_until[g] = now + self.hold
        fresh = [g for g in groups if now - self.last_logged.get(g, -1e9) > 1.0]
        for g in groups:
            self.last_logged[g] = now
        if fresh:  # 핫키 이벤트와 표정 상태 확인이 같은 조작을 두 번 잡으면 한 번만 알려요
            log(f"{time.strftime('%H:%M:%S')}  ✋ 수동 조작 감지 ({why}) → {', '.join(sorted(groups))} 그룹 "
                f"{self.hold:.0f}초 동안 자동 제어 양보")

    def block_all(self, now=None):
        now = time.monotonic() if now is None else now
        for g in self.engine.groups:
            self.blocked_until[g] = now + self.hold

    def update(self, now=None):
        now = time.monotonic() if now is None else now
        for ev in self.vts.poll_events():
            if ev.get("messageType") != "HotkeyTriggeredEvent":
                continue
            d = ev.get("data", {})
            hid = d.get("hotkeyID")
            if d.get("hotkeyTriggeredByAPI") and now - self.our_hotkeys.get(hid, -1e9) < 1.5:
                continue  # 도구가 보낸 것
            labels = list(self.hk_labels.get(hid, [])) + list(self.file_labels.get(d.get("hotkeyFile"), []))
            if self.hotkeys and self.hotkeys.pressed_within(0.4):
                log(f"[경고] 전역 단축키와 VTS 핫키 '{d.get('hotkeyName')}'가 동시에 눌렸어요. "
                    "같은 키 조합이면 설정에서 단축키를 바꿔 주세요.")
            if labels:
                self._manual(labels, f"핫키 '{d.get('hotkeyName')}'", now)
        if now - self.last_poll >= self.poll_sec and self.file_labels:
            self.last_poll = now
            try:
                states = {e["file"]: bool(e.get("active")) for e in self.vts.expressions()}
            except Exception:
                states = {}
            for f, labs in self.file_labels.items():
                if f not in states:
                    continue
                act = states[f]
                if act != self.expected.get(f, False):
                    self.expected[f] = act
                    if act:
                        self.user_on.add(f)
                    else:
                        self.user_on.discard(f)
                    self._manual(labs, f"표정 '{f}' {'켬' if act else '끔'}", now)
        # 사용자가 켠 표정이 켜져 있는 동안은 계속 양보
        for f in self.user_on:
            for l in self.file_labels.get(f, []):
                g = self.engine.group_of(l)
                if g:
                    self.blocked_until[g] = max(self.blocked_until.get(g, 0), now + 0.5)

    def blocked(self, now=None):
        now = time.monotonic() if now is None else now
        return {g: t - now for g, t in self.blocked_until.items() if t > now}
