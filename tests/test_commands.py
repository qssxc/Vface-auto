import json, time
from helpers import *
from mock_vts import MockVTS
core.CONFIG_PATH = Path("/tmp/app_webcam/config.json"); core.DATA_ROOT = Path("/tmp/app_webcam/data"); core.TOKEN_PATH = core.DATA_ROOT / "vts_token.txt"
cfg = core.load_config(); cfg["manual"]["hold_sec"] = 2; cfg["hotkeys"]["enabled"] = False
vts = MockVTS(port=8001)
vts.expr = {"XD.exp3.json": False, "Pout.exp3.json": False, "TailWag.exp3.json": False}
vts.hotkeys = [{"name": "XDKey", "hotkeyID": "hkXD", "type": "ToggleExpression", "file": "XD.exp3.json"},
               {"name": "PoutKey", "hotkeyID": "hkPO", "type": "ToggleExpression", "file": "Pout.exp3.json"}]
core.SOURCE_FACTORY = lambda c, names: FakeSource([("smile", 12)], bs_frame, names)
s = core.LiveSession(cfg, hotkeys=False)
class FakeHK:  # '방금 전역 단축키가 눌렸다'고 흉내
    def pressed_within(self, sec): return True
    def stop(self): pass
t0 = time.monotonic(); plan = {2.0: "release_all", 5.0: "pause", 6.5: "pause", 9.0: "collide"}
states = []
while True:
    snap = s.step()
    if snap is None: break
    t = time.monotonic() - t0
    for ct in list(plan):
        if t >= ct:
            c = plan.pop(ct); print(f"[{t:4.1f}s] {c}")
            if c == "collide":
                s.guard.hotkeys = FakeHK(); vts.user_hotkey("XDKey")
            else:
                s.command(c)
    states.append((round(t, 1), vts.expr["TailWag.exp3.json"], snap["paused"]))
s.close()
show = {}
for t, on, p in states:
    show.setdefault(int(t), (on, p))
print("초별 TailWag(웃음 표정) 켜짐 / 일시정지:", show)
