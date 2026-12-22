"""가짜 OBS (obs-websocket v5). 실제 규칙을 흉내 내요:
- Hello(op 0)에 authentication(challenge·salt) → Identify(op 1)의 인증 문자열이 틀리면 종료 코드 4009
- GetSourceScreenshot: imageFormat 필수, imageWidth 8~4096, 없는 소스는 코드 600, imageData는 data URI
"""
import asyncio, base64, hashlib, json, threading, time

def _auth(password, salt, challenge):
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()

class MockOBS:
    def __init__(self, port=4466, password="secret", sources=("카메라", "VTube Studio")):
        self.port, self.password, self.sources = port, password, list(sources)
        self.delay = 0.0                    # 스크린샷 응답을 늦춰서 '바쁜 OBS' 흉내
        self.data_uri = True                # False면 순수 base64로 보내요
        self.color = (0, 200, 0)            # 보내는 그림 색 (BGR)
        self.shots = []                     # (시각, requestData)
        self.identified = 0
        self.loop = self.server = None
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(5)

    def _run(self):
        import websockets
        async def main():
            self.loop = asyncio.get_running_loop()
            self.stop_fut = self.loop.create_future()
            async with websockets.serve(self._handler, "localhost", self.port) as srv:
                self.server = srv
                self._ready.set()
                await self.stop_fut
        asyncio.run(main())

    def stop(self):
        if self.loop:
            self.loop.call_soon_threadsafe(lambda: self.stop_fut.done() or self.stop_fut.set_result(True))
            time.sleep(0.3)

    def _jpg(self, w):
        import cv2, numpy as np
        h = max(8, int(w * 9 / 16))
        img = np.zeros((h, w, 3), np.uint8); img[:] = self.color
        ok, buf = cv2.imencode(".jpg", img)
        return base64.b64encode(buf.tobytes()).decode()

    async def _handler(self, ws):
        import websockets
        try:
            await self._serve(ws)
        except websockets.exceptions.ConnectionClosed:
            pass                            # 가짜 OBS를 끌 때 (실제 OBS 종료 흉내)

    async def _serve(self, ws):
        salt, challenge = "SALT123", f"CH{time.monotonic()}"
        hello = {"obsStudioVersion": "31.0.0", "obsWebSocketVersion": "5.5.0", "rpcVersion": 1}
        if self.password:
            hello["authentication"] = {"challenge": challenge, "salt": salt}
        await ws.send(json.dumps({"op": 0, "d": hello}))
        m = json.loads(await ws.recv())
        if m.get("op") != 1:
            await ws.close(4007, "NotIdentified"); return
        if self.password and m["d"].get("authentication") != _auth(self.password, salt, challenge):
            await ws.close(4009, "Authentication failed."); return
        self.identified += 1
        await ws.send(json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}))
        async for raw in ws:
            m = json.loads(raw)
            if m.get("op") != 6:
                continue
            d = m["d"]; rt = d["requestType"]; rd = d.get("requestData") or {}
            status, resp = {"result": True, "code": 100}, {}
            if rt == "GetSceneList":
                resp = {"currentProgramSceneName": "장면", "scenes": [{"sceneName": "장면", "sceneIndex": 0}]}
            elif rt == "GetInputList":
                resp = {"inputs": [{"inputName": s, "inputKind": "dshow_input"} for s in self.sources]}
            elif rt == "GetSourceScreenshot":
                self.shots.append((time.monotonic(), rd))
                w = rd.get("imageWidth", 1920)
                if "imageFormat" not in rd:
                    status = {"result": False, "code": 300, "comment": "Your request is missing the `imageFormat` field."}
                elif not 8 <= w <= 4096:
                    status = {"result": False, "code": 402, "comment": "imageWidth out of range"}
                elif rd.get("sourceName") not in self.sources + ["장면"]:
                    status = {"result": False, "code": 600, "comment": "No source was found by the name of `%s`." % rd.get("sourceName")}
                else:
                    if self.delay:
                        await asyncio.sleep(self.delay)
                    b64 = self._jpg(int(w))
                    resp = {"imageData": ("data:image/jpg;base64," + b64) if self.data_uri else b64}
            else:
                status = {"result": False, "code": 204, "comment": "Unknown request type."}
            await ws.send(json.dumps({"op": 7, "d": {"requestType": rt, "requestId": d["requestId"],
                                                     "requestStatus": status, "responseData": resp}}))
