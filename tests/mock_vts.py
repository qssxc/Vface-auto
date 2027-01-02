"""가짜 VTube Studio API 서버 (상태 유지: 표정 on/off, 핫키, 파라미터, 이벤트, 트래킹 입력값)."""
import asyncio, json, threading, time

# VTS 기본 입력 이름 (VTS 위키의 VTS Model Settings · Hand Tracking · Lipsync). 커스텀 입력은 이 이름을 쓸 수 없어요.
DEFAULT_INPUTS = set("""FaceAngleX FaceAngleY FaceAngleZ FacePositionX FacePositionY FacePositionZ MouthSmile MouthOpen MouthX
    Brows BrowLeftY BrowRightY EyeOpenLeft EyeOpenRight EyeLeftX EyeLeftY EyeRightX EyeRightY CheekPuff TongueOut FaceAngry
    MousePositionX MousePositionY VoiceVolume VoiceFrequency VoiceVolumePlusMouthOpen VoiceFrequencyPlusMouthSmile
    VoiceA VoiceI VoiceU VoiceE VoiceO VoiceSilence BothHandsFound HandDistance""".split()) | {
    f"Hand{side}{n}" for side in ("Left", "Right") for n in
    ("Found", "PositionX", "PositionY", "PositionZ", "AngleX", "AngleZ", "Open",
     "Finger_1_Thumb", "Finger_2_Index", "Finger_3_Middle", "Finger_4_Ring", "Finger_5_Pinky")}


class MockVTS:
    def __init__(self, port=8001, ping=20):
        self.port = port
        self.ping = ping                   # 연결 확인 신호(ping)를 보내는 간격(초)
        self.expr = {}                     # file -> active
        self.hotkeys = []                  # [{name, hotkeyID, type, file}]
        self.params = {}
        self.injects = []
        self.log = []                      # (t, messageType, data)
        self.inputs = lambda: {}           # 트래킹 값 공급 함수
        self.face_found = True
        self.custom = lambda: []           # 다른 플러그인(VBridger 등)이 만든 커스텀 입력 [{name, addedBy, value, min, max}]
        self.plugin_name = "?"
        self.subs = []                     # (ws, eventName)
        self.loop = None
        threading.Thread(target=self._run, daemon=True).start()
        time.sleep(0.6)

    def _run(self):
        import websockets
        async def main():
            self.loop = asyncio.get_running_loop()
            async with websockets.serve(self._handler, "localhost", self.port, ping_interval=self.ping):
                await asyncio.Future()
        asyncio.run(main())

    async def _event(self, name, data):
        for ws, ev in list(self.subs):
            if ev == name:
                try:
                    await ws.send(json.dumps({"apiName": "VTubeStudioPublicAPI", "messageType": name, "data": data}))
                except Exception:
                    pass

    def _toggle_hotkey(self, h):
        if h.get("type") == "ToggleExpression" and h.get("file"):
            self.expr[h["file"]] = not self.expr.get(h["file"], False)

    async def _handler(self, ws):
        async for raw in ws:
            m = json.loads(raw); mt = m["messageType"]; d = {}; data = m.get("data") or {}
            self.log.append((time.monotonic(), mt, data))
            bad = [k for k in ("pluginName", "pluginDeveloper") if mt.startswith("Authentication")
                   and not 3 <= len(str(data.get(k, ""))) <= 32]
            if bad:                                       # 실제 VTS처럼 3~32자가 아니면 거부
                await ws.send(json.dumps({"apiName": "VTubeStudioPublicAPI", "requestID": m["requestID"],
                    "messageType": "APIError", "data": {"errorID": 2 if bad[0] == "pluginName" else 3,
                    "message": "You didn't provide a developer name or the developer name you provided is invalid. "
                               "Check the documentation." if bad[0] == "pluginDeveloper" else "Invalid plugin name."}}))
                continue
            if mt == "AuthenticationTokenRequest":
                self.plugin_name = data.get("pluginName", "?"); d = {"authenticationToken": "TOK"}
            elif mt == "AuthenticationRequest":
                self.plugin_name = data.get("pluginName", self.plugin_name); d = {"authenticated": True}
            elif mt == "HotkeysInCurrentModelRequest": d = {"availableHotkeys": [dict(h, keyCombination=[]) for h in self.hotkeys]}
            elif mt == "ExpressionStateRequest": d = {"expressions": [{"name": f.split(".")[0], "file": f, "active": a} for f, a in self.expr.items()]}
            elif mt == "ExpressionActivationRequest": self.expr[data["expressionFile"]] = bool(data["active"])
            elif mt == "HotkeyTriggerRequest":
                h = next((h for h in self.hotkeys if h["hotkeyID"] == data["hotkeyID"]), None)
                if h:
                    self._toggle_hotkey(h)
                    await self._event("HotkeyTriggeredEvent", {"hotkeyID": h["hotkeyID"], "hotkeyName": h["name"],
                        "hotkeyAction": h.get("type"), "hotkeyFile": h.get("file", ""), "hotkeyTriggeredByAPI": True})
            elif mt == "EventSubscriptionRequest":
                self.subs.append((ws, data["eventName"])); d = {"subscribedEventCount": 1, "subscribedEvents": [data["eventName"]]}
            elif mt == "ParameterCreationRequest":
                if data["parameterName"] in DEFAULT_INPUTS:   # 실제 VTS처럼 기본 입력 이름은 거부 (CustomParamDefaultParamNameNotAllowed)
                    await ws.send(json.dumps({"apiName": "VTubeStudioPublicAPI", "requestID": m["requestID"],
                        "messageType": "APIError", "data": {"errorID": 354, "message": "Default parameter names are not allowed."}}))
                    continue
                self.params[data["parameterName"]] = data; d = {"parameterName": data["parameterName"]}
            elif mt == "InjectParameterDataRequest": self.injects.append({p["id"]: p["value"] for p in data["parameterValues"]})
            elif mt == "InputParameterListRequest":
                vals, made = self.inputs(), self.custom()
                clash = [p["name"] for p in made if p["name"] in DEFAULT_INPUTS]
                assert not clash, f"테스트 오류: 실제 VTS에서는 기본 입력 이름으로 커스텀 입력을 만들 수 없어요: {clash}"
                own = [{"name": k, "addedBy": self.plugin_name, "value": self.injects[-1].get(k, 0) if self.injects else 0,
                        "min": v.get("min", 0), "max": v.get("max", 1), "defaultValue": v.get("defaultValue", 0)}
                       for k, v in self.params.items()]
                d = {"modelLoaded": True, "customParameters": [dict(p, defaultValue=p.get("defaultValue", 0)) for p in made] + own,
                     "defaultParameters": [{"name": k, "addedBy": "VTube Studio", "value": v, "min": -1, "max": 1, "defaultValue": 0} for k, v in vals.items()]}
            elif mt == "FaceFoundRequest": d = {"found": self.face_found}
            elif mt == "APIStateRequest": d = {"active": True, "vTubeStudioVersion": "1.28.15", "currentSessionAuthenticated": False}
            elif mt == "CurrentModelRequest": d = {"modelLoaded": True, "modelName": "TestFox", "modelID": "m1"}
            await ws.send(json.dumps({"apiName": "VTubeStudioPublicAPI", "requestID": m["requestID"],
                                      "messageType": mt.replace("Request", "Response"), "data": d}))

    # ---- 테스트에서 '사용자가 직접 누른 것'처럼 흉내내기
    def user_hotkey(self, name):
        h = next(h for h in self.hotkeys if h["name"] == name)
        self._toggle_hotkey(h)
        asyncio.run_coroutine_threadsafe(self._event("HotkeyTriggeredEvent", {
            "hotkeyID": h["hotkeyID"], "hotkeyName": h["name"], "hotkeyAction": h.get("type"),
            "hotkeyFile": h.get("file", ""), "hotkeyTriggeredByAPI": False}), self.loop).result(2)

    def user_set_expression(self, file, active):
        self.expr[file] = active

    def count(self, mt):
        return sum(1 for _, t, _ in self.log if t == mt)
