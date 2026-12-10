"""전역 단축키 (창이 앞에 없어도, Stream Deck 입력 포함)."""
import time

from .logs import log


# ----------------------------------------------------------------------------
# 전역 단축키 (창이 앞에 없어도 동작)
# ----------------------------------------------------------------------------
ACTION_NAMES = {"pause": "일시정지", "mark": "표시", "release_all": "모두 끄기", "toggle_triggers": "표정 on/off 전환"}


class GlobalHotkeys:
    ACTIONS = ("pause", "mark", "release_all", "toggle_triggers")

    def __init__(self, cfg, out_queue, actions=ACTIONS):
        self.q = out_queue
        self.listener = None
        self.last_press = 0.0
        hk = cfg["hotkeys"]
        if not hk.get("enabled", True):
            return
        combos = {}
        for a in actions:
            combo = (hk.get(a) or "").strip()
            if combo:
                combos[a] = combo
        if not combos:
            return
        try:
            from pynput import keyboard
        except Exception as e:
            log(f"[경고] 전역 단축키를 켤 수 없어요: {e}")
            return
        # pynput의 GlobalHotKeys는 프로그램이 보낸 키(Stream Deck·매크로)를 무시해서, 직접 조합을 맞춰요
        self.hks = []
        for a, combo in combos.items():
            try:
                self.hks.append(keyboard.HotKey(keyboard.HotKey.parse(combo), lambda act=a: self._fire(act)))
            except Exception:
                log(f"[경고] 단축키 형식이 잘못됐어요: {ACTION_NAMES.get(a, a)} = {combo!r} (예: <ctrl>+<alt>+<shift>+p)")

        def on_press(key, *_):
            k = self.listener.canonical(key)
            for h in self.hks:
                h.press(k)

        def on_release(key, *_):
            k = self.listener.canonical(key)
            for h in self.hks:
                h.release(k)
        try:
            self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
            self.listener.daemon = True
            self.listener.start()
            log("[안내] 전역 단축키: " + ", ".join(f"{ACTION_NAMES.get(a, a)} {c}" for a, c in combos.items()))
        except Exception as e:
            self.listener = None
            log(f"[경고] 전역 단축키를 켤 수 없어요: {e}")

    def _fire(self, action):
        self.last_press = time.monotonic()
        self.q.put(("hotkey", action))

    def pressed_within(self, sec):
        return time.monotonic() - self.last_press < sec

    def stop(self):
        if self.listener:
            try:
                self.listener.stop()
            except Exception:
                pass
