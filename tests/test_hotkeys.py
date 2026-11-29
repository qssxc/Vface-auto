import queue, time
from helpers import *
from pynput.keyboard import Controller, Key
cfg = core.fill_defaults(json.loads(json.dumps(core.DEFAULT_CONFIG)))
q = queue.Queue()
hk = core.GlobalHotkeys(cfg, q)
time.sleep(0.8)
kb = Controller()
def combo(ch):
    with kb.pressed(Key.ctrl), kb.pressed(Key.alt), kb.pressed(Key.shift):
        kb.press(ch); kb.release(ch)
    time.sleep(0.3)
for ch in "pmxt": combo(ch)
kb.press("p"); kb.release("p"); time.sleep(0.3)        # 조합 없이 p만 → 반응하면 안 됨
got = []
while not q.empty(): got.append(q.get())
print("받은 명령:", got)
print("최근 눌림 감지:", hk.pressed_within(5))
hk.stop()
