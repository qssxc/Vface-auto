"""VBridger 입력: VTS 커스텀 입력으로 들어온 VBridger 출력 (정규화 · 값 움직임으로 얼굴 판단)."""
import time

from ..config import plugin_ids
from ..logs import AppError, log
from ..vts_api import VTSClient
from .glyph import GLYPH_KEYS, draw_face_glyph
from .vts import VTSSource


INPUT_SNAPSHOT = {}   # VBridger 입력이 마지막으로 본 값 (문제 보고용)


def own_param_names(cfg):
    return {m.get("param") for m in cfg.get("motions", []) if m.get("param")}


def select_custom_inputs(custom, cfg):
    """VTS 커스텀 입력 중 VBridger(또는 다른 트래킹 플러그인) 값을 골라요. 이 도구가 만든 꼬리·귀 값은 빼요
    (자기 출력을 다시 입력으로 배우면 안 돼요)."""
    own = own_param_names(cfg)
    me = plugin_ids(cfg["vts"])[0]
    cand = [p for p in custom if p.get("name") and p["name"] not in own and p.get("addedBy", "") != me]
    want = str(cfg["input"].get("vbridger_added_by", "auto") or "").strip().lower()
    if want in ("", "*", "all"):
        return cand
    if want == "auto":
        vb = [p for p in cand if "vbridger" in str(p.get("addedBy", "")).lower()]
        return vb or cand
    return [p for p in cand if want in str(p.get("addedBy", "")).lower()]


class VBridgerSource(VTSSource):
    """VBridger가 VTS에 만든 커스텀 입력을 받아요. 아이폰은 VBridger에 직접 연결되고 VTS 자체 트래킹은
    보통 꺼져 있어서, '얼굴 있음'은 VTS 대신 값이 움직이는지로 판단해요."""
    kind = "vbridger"

    def __init__(self, cfg, names=None):
        self.cfg = cfg
        self.norm = bool(cfg["input"].get("vbridger_normalize", True))
        self.still = max(0.2, float(cfg["input"].get("vbridger_still_sec", 1.0)))
        self.ranges, self.defaults, self.prev, self.warned = {}, {}, None, False
        self._snap_t, self._vts_found, self._is_moving = 0.0, None, None
        self.last_change = time.monotonic()
        self.client = VTSClient(cfg["vts"], role="입력")
        try:
            self._setup(cfg, names)
        except Exception:
            self.client.close()
            raise

    def _setup(self, cfg, names):
        self.client.authenticate()
        self.interval = 1.0 / max(1.0, min(float(cfg["input"].get("vts_fps", 30)), 50.0))
        self.last = 0.0
        avail = self._fetch()
        if not avail:
            raise AppError("VTS에서 VBridger 값을 찾지 못했어요.\n"
                           "1. VBridger에서 'Connect'를 누르고 VTS에서 플러그인을 '허용'했는지\n"
                           "2. VBridger에서 'Start Sending'을 눌렀는지\n"
                           "3. VTS의 'Start API'가 켜져 있는지 확인하세요.")
        self.names = list(names) if names else sorted(avail)
        missing = [n for n in self.names if n not in avail]
        if names and len(missing) * 2 >= len(self.names):
            raise AppError(f"VBridger 출력 이름이 학습할 때와 많이 달라요 (없음 {len(missing)}/{len(self.names)}개: "
                           f"{missing[:5]}{' …' if len(missing) > 5 else ''}).\n"
                           "VBridger 설정 파일을 바꿨다면 지금 설정으로 다시 녹화하고 학습해 주세요.")
        if missing:
            log(f"[경고] VBridger에 없는 값은 0으로 처리해요: {missing[:8]}{' …' if len(missing) > 8 else ''} "
                "(VBridger 설정 파일을 바꿨나요?)")
        self.values = avail
        log(f"[안내] VBridger 입력 {len(self.names)}개: " + ", ".join(
            f"{n}({self.ranges[n][0]:g}~{self.ranges[n][1]:g})" for n in self.names[:15] if n in self.ranges)
            + (" …" if len(self.names) > 15 else "")
            + (f"  · 만든 곳: {sorted({r[2] for r in self.ranges.values()})}" if self.ranges else ""))
        if not any("vbridger" in str(r[2]).lower() for r in self.ranges.values()):
            log("[경고] 'VBridger'라는 이름의 플러그인 값을 못 찾아서 다른 플러그인 값을 쓰고 있어요. "
                "VBridger가 아니라면 VBridger를 켠 뒤 다시 시작하거나, 고급 설정의 input.vbridger_added_by에 "
                "플러그인 이름을 넣어 주세요.")

    def _fetch(self):
        d = self.client.request("InputParameterListRequest")
        self.defaults = {p["name"]: float(p.get("value", 0.0)) for p in d.get("defaultParameters", [])}
        out = {}
        for p in select_custom_inputs(d.get("customParameters", []), self.cfg):
            v = float(p.get("value", 0.0))
            lo, hi = float(p.get("min", 0.0)), float(p.get("max", 1.0))
            self.ranges[p["name"]] = (lo, hi, p.get("addedBy", ""))
            if self.norm and hi > lo:
                v =(v - lo) / (hi - lo)
            out[p["name"]] = v
        now = time.monotonic()
        if now - self._snap_t > 1.0:
            self._snap_t = now
            custom = d.get("customParameters", [])
            INPUT_SNAPSHOT.clear()
            INPUT_SNAPSHOT.update(
                source="vbridger", time=time.strftime("%H:%M:%S"), vts_found=self._vts_found, moving=self._is_moving,
                custom=[(p.get("name"), p.get("addedBy", "")) for p in custom],
                values=[(p["name"], float(p.get("value", 0.0)), float(p.get("min", 0.0)), float(p.get("max", 1.0)),
                         out.get(p["name"], 0.0)) for p in select_custom_inputs(custom, self.cfg)])
        return out

    def _moving(self, now):
        cur = self.values
        if self.prev is None or any(abs(cur.get(k, 0.0) - v) > 1e-6 for k, v in self.prev.items()) \
                or set(cur) != set(self.prev):
            self.last_change = now
        self.prev = dict(cur)
        return now - self.last_change < self.still

    def read(self):
        wait = self.interval - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        try:
            self.values = self._fetch()
            try:
                vts_found = bool(self.client.request("FaceFoundRequest").get("found", False))
            except Exception:
                vts_found = False
        except Exception as e:
            log(f"[오류] VTS 입력 연결이 끊겼어요: {e}")
            return None, None
        moving = self._moving(self.last)
        self._vts_found, self._is_moving = vts_found, moving
        found = moving or (vts_found and bool(self.values))
        if not found and not self.warned:
            log(f"[경고] VBridger 값이 {self.still:g}초 넘게 그대로예요. 얼굴이 아이폰 화면 안에 있는지, "
                "VBridger에서 'Start Sending'이 켜져 있는지 확인하세요.")
        self.warned = not found
        glyph = dict(self.defaults)
        glyph.update({k: v for k, v in self.values.items() if k in GLYPH_KEYS})
        img = draw_face_glyph(glyph, found)
        if not found:
            return img, None
        return img, [self.values.get(n, 0.0) for n in self.names]
