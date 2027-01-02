"""VTS가 연결 확인 신호(ping)를 보내도 감지가 멈추지 않는지 (예전에는 신호가 올 때마다 최대 10초 멈췄어요)"""
import faulthandler, tempfile
faulthandler.dump_traceback_later(20, exit=True)      # 예전 코드에서는 여기서 못 빠져나와요 → 20초 뒤 실패로
from helpers import *
from mock_vts import MockVTS

tmp = setup_app(Path(tempfile.gettempdir()) / "app_ping", json.loads(json.dumps(core.DEFAULT_CONFIG)))
vts = MockVTS(port=8992, ping=0.4)
vts.hotkeys = [{"name": "내가 누른 핫키", "hotkeyID": "h1", "type": "Other"}]
c = core.VTSClient({"host": "localhost", "port": 8992, "plugin_name": "VTS Auto Expression", "plugin_developer": "Vface-auto"})
c.authenticate(); c.subscribe("HotkeyTriggeredEvent")

slowest, events, pressed, t0 = 0.0, [], 0, time.monotonic()
while time.monotonic() - t0 < 4:                 # 신호가 10번쯤 와요
    t = time.monotonic(); events += c.poll_events(); slowest = max(slowest, time.monotonic() - t)
    if pressed < 3 and time.monotonic() - t0 > pressed + 0.9:
        vts.user_hotkey("내가 누른 핫키"); pressed += 1
    time.sleep(0.01)
print(f"가장 오래 걸린 확인: {slowest * 1000:.0f}ms, 받은 이벤트 {len(events)}개")
assert slowest < 0.3, "ping이 오면 다음 메시지를 기다리느라 멈춰요"
assert len(events) == 3 and all(e["data"]["hotkeyID"] == "h1" for e in events), events
assert c.request("APIStateRequest")["active"], "신호에 답해서 연결이 그대로예요"
c.close()
assert c.poll_events() == []                     # 끊긴 뒤에 불러도 오류 없이
print("PING OK")
