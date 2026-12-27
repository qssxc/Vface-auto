"""VBridger 입력: VBridger가 VTS로 보내는 값 전부 (값 움직임으로 얼굴 판단).

VBridger 값은 VTS 안에서 두 곳으로 나뉘어 들어와요. 둘 다 읽어야 얼굴 전체가 돼요.
  · 이름이 VTS 기본 입력과 같은 값(MouthSmile, EyeOpenLeft, FaceAngleX …) → VTS 기본 입력에 그대로 들어가요.
    VTS가 기본 입력 이름으로는 커스텀 입력을 만들지 못하게 해서, 웃음·눈·눈썹·고개는 커스텀 쪽에 없어요.
  · 그 밖의 값(JawOpen, BodyAngleX …) → VBridger가 만든 커스텀 입력. 범위가 제각각이라 0~1로 맞춰요.
"""
import time

from ..config import plugin_ids
from ..logs import AppError, log
from ..vts_api import VTSClient
from .glyph import GLYPH_KEYS, draw_face_glyph
from .vts import VTSSource, face_inputs


INPUT_SNAPSHOT = {}   # VBridger 입력이 마지막으로 본 값 (문제 보고용)
FACE_NAMES = GLYPH_KEYS | {"FaceAngry"}     # VTS 기본 얼굴 값 (VBridger 설정과 상관없이 늘 있어요)

# VBridger는 VTS에 연결할 때마다 자기 커스텀 입력을 모두 지우고, 1초쯤 뒤 지금 설정의 것으로 다시 만들어요 (VBridger 실행 기록으로 확인).
# 그 사이에 값이 안 보이는 걸 '설정이 바뀜'으로 보지 않게 기다려요.
SETTLE_SEC = 3.0      # 켤 때: 값이 안 맞으면 이 시간까지 다시 봐요
RECONNECT_SEC = 5.0   # 켜져 있을 때: 값이 이만큼 계속 없으면 설정이 바뀐 거예요

NO_VALUES = "VBridger에서 값이 안 와요."


class NamesChanged(AppError):
    """VBridger 설정이 바뀌어서, 녹화나 모델이 쓰는 값이 지금은 절반 넘게 없어요."""


def gone_names(names, have, base=FACE_NAMES):
    """names 중 VBridger가 따로 만든 값이 have에 절반 이상 없으면 그 이름들, 아니면 [].
    base(VTS 기본 입력 이름)는 VBridger 설정이 바뀌어도 있으니까 빼고 세요."""
    made = [n for n in names if n not in base]
    gone = [n for n in made if n not in have]
    return gone if len(gone) * 2 >= len(made) else []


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


def select_default_inputs(defaults, cfg):
    """VTS 기본 입력 이름 중 VBridger가 채우는 얼굴 값(웃음·눈·눈썹·고개)을 골라요. 마이크·양손 값은 빼요
    (VBridger가 아니라 VTS가 재는 값이고, 얼굴이 없어도 움직여서 '얼굴 있음' 판단이 틀려져요)."""
    return [n for n in face_inputs(defaults, cfg) if not n.startswith(("Voice", "BothHands"))]


def is_sending(made):
    """VBridger가 지금 값을 보내는 중인지 (made: select_custom_inputs로 고른 커스텀 입력).
    VBridger가 만든 값은 VBridger를 꺼도 이름이 VTS에 남고, 1초 넘게 안 보내면 VTS가 모두 기본값으로 되돌려요.
    웃음·눈 같은 VTS 기본 값은 보지 않아요: VTS 자체 트래킹도 움직이는데, 누가 보낸 값인지 VTS가 알려 주지 않아요."""
    return any(abs(float(p.get("value", 0.0)) - float(p.get("defaultValue", 0.0))) > 1e-6 for p in made)


def has_face_values(names):
    """웃음·눈 같은 VTS 기본 얼굴 값이 들어 있는지. 0.9.8까지는 커스텀 값만 읽어서, 그때 만든 VBridger 녹화·모델에는 없어요."""
    return any(n in GLYPH_KEYS for n in names)


class VBridgerSource(VTSSource):
    """VBridger가 VTS로 보내는 값을 받아요 (VTS 기본 얼굴 값 + VBridger가 만든 커스텀 값). 아이폰은 VBridger에
    직접 연결되고 VTS 자체 트래킹은 보통 꺼져 있어서, '얼굴 있음'은 VTS 대신 값이 움직이는지로 판단해요.
    VTS 자체 트래킹이 켜져 있어도 VBridger가 값을 안 보내면 '얼굴 없음'이에요 (VTS 카메라의 얼굴로 배우면 안 돼요)."""
    kind = "vbridger"

    def __init__(self, cfg, names=None):
        self.cfg = cfg
        self.norm = bool(cfg["input"].get("vbridger_normalize", True))
        self.still = max(0.2, float(cfg["input"].get("vbridger_still_sec", 1.0)))
        self.ranges, self.defaults, self.prev = {}, {}, None
        self.warned = set()                      # 얼굴이 없어진 뒤로 이미 로그에 적은 까닭
        self.sending = self.changed = False       # changed: 켜져 있는 동안 VBridger 설정이 바뀌었는지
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
        avail, gone = self._wait_names(names or [])
        # VTS 기본 값은 VBridger가 없어도 있으니까, VBridger가 있는지는 커스텀 값으로 확인해요
        if not self.ranges or (gone and not self._from_vbridger()):
            raise AppError("VTS에서 VBridger 값을 찾지 못했어요.\n"
                           "1. VBridger에서 'Connect'를 누르고 VTS에서 플러그인을 '허용'했는지\n"
                           "2. VBridger에서 'Start Sending'을 눌렀는지\n"
                           "3. VTS의 'Start API'가 켜져 있는지 확인하세요.")
        self.names = list(names) if names else sorted(avail)
        extra = [n for n in self.names if n not in self.defaults]
        missing = [n for n in extra if n not in avail]
        if gone:
            raise NamesChanged("VBridger 설정이 표정을 녹화할 때와 많이 달라요.\n"
                               "[② 녹화·학습] 탭에서 지금 설정으로 다시 녹화하고 학습해 주세요. 예전 녹화는 지우지 않고 따로 보관해요.\n"
                               "VBridger 설정을 그때 것으로 되돌리면 다시 녹화하지 않아도 돼요.\n\n"
                               f"없는 값 {len(gone)}/{len(extra)}개: {', '.join(gone[:8])}{' …' if len(gone) > 8 else ''}")
        if missing:
            log(f"[경고] VBridger에 없는 값은 0으로 처리해요: {missing[:8]}{' …' if len(missing) > 8 else ''} "
                "(VBridger 설정 파일을 바꿨나요?)")
        self.values = avail
        self.fit_at = time.monotonic()      # 값 이름이 마지막으로 맞았던 때
        log(f"[안내] VBridger 입력 {len(self.names)}개: 얼굴 값(웃음·눈·눈썹·고개) {len(self.names) - len(extra)}개 + "
            f"추가 값 {len(extra)}개 " + ", ".join(
                f"{n}({self.ranges[n][0]:g}~{self.ranges[n][1]:g})" for n in extra[:15] if n in self.ranges)
            + (" …" if len(extra) > 15 else "") + f"  · 만든 곳: {sorted({r[2] for r in self.ranges.values()})}")
        if names and not has_face_values(names):
            log("[안내] 예전에 학습한 모델이라 VBridger의 웃음·눈·눈썹·고개 값은 아직 안 써요. "
                "다시 녹화하고 학습하면 표정을 더 잘 알아봐요.")
        if not self._from_vbridger():
            log("[경고] 'VBridger'라는 이름의 플러그인 값을 못 찾아서 다른 플러그인 값을 쓰고 있어요. "
                "VBridger가 아니라면 VBridger를 켠 뒤 다시 시작하거나, 고급 설정의 input.vbridger_added_by에 "
                "플러그인 이름을 넣어 주세요.")

    def _from_vbridger(self):
        """고른 커스텀 값이 VBridger(또는 설정에 이름을 적은 플러그인)가 만든 것인지. auto는 VBridger가 없으면 다른 플러그인 값을 골라요."""
        want = str(self.cfg["input"].get("vbridger_added_by", "auto") or "").strip().lower()
        return bool(self.ranges) and (want not in ("", "*", "all", "auto")
                                      or any("vbridger" in str(r[2]).lower() for r in self.ranges.values()))

    def _wait_names(self, names):
        """지금 값과 names 중 없어진 이름(gone_names)을 받아요. VBridger가 값을 다시 만드는 중일 수 있으니 안 맞으면 조금 더 봐요.
        새로 녹화할 때(names가 비었을 때)는 만들다 만 목록을 쓰지 않게, 목록이 두 번 같을 때까지 봐요."""
        end, last = time.monotonic() + SETTLE_SEC, None
        while True:
            self.ranges = {}
            avail = self._fetch()
            gone = gone_names(names, avail, self.defaults)
            settled = bool(names) or set(self.ranges) == last
            if (self._from_vbridger() and not gone and settled) or time.monotonic() >= end:
                return avail, gone
            last = set(self.ranges)
            time.sleep(0.25)

    def _fetch(self):
        d = self.client.request("InputParameterListRequest")
        base, custom = d.get("defaultParameters", []), d.get("customParameters", [])
        self.defaults = {p["name"]: float(p.get("value", 0.0)) for p in base}
        face = select_default_inputs(self.defaults, self.cfg)
        made = select_custom_inputs(custom, self.cfg)
        out = {n: self.defaults[n] for n in face}      # VTS 입력일 때와 같은 원래 값 (고개는 도 단위)
        for p in made:
            v = float(p.get("value", 0.0))
            lo, hi = float(p.get("min", 0.0)), float(p.get("max", 1.0))
            self.ranges[p["name"]] = (lo, hi, p.get("addedBy", ""))
            if self.norm and hi > lo:
                v =(v - lo) / (hi - lo)
            out[p["name"]] = v
        # 안 보내는 동안의 값은 모두 기본값이거나('눈 감은 얼굴'로 보여요) VTS 카메라의 얼굴이에요. 둘 다 쓰면 안 돼요.
        self.sending = is_sending(made)
        now = time.monotonic()
        if now - self._snap_t > 1.0:
            self._snap_t = now
            INPUT_SNAPSHOT.clear()
            INPUT_SNAPSHOT.update(
                source="vbridger", time=time.strftime("%H:%M:%S"), vts_found=self._vts_found, moving=self._is_moving,
                sending=self.sending,
                custom=[(p.get("name"), p.get("addedBy", "")) for p in custom],
                face=[(n, self.defaults[n]) for n in face],
                values=[(p["name"], float(p.get("value", 0.0)), float(p.get("min", 0.0)), float(p.get("max", 1.0)),
                         out.get(p["name"], 0.0)) for p in made])
        return out

    def _moving(self, now):
        cur = self.values
        if self.prev is None or any(abs(cur.get(k, 0.0) - v) > 1e-6 for k, v in self.prev.items()) \
                or set(cur) != set(self.prev):
            self.last_change = now
        self.prev = dict(cur)
        return now - self.last_change < self.still

    def _why(self, vts_found):
        """'얼굴 없음'인 까닭과 할 일. 첫 문장은 실행 화면에 한 줄로 따로 쓰여요."""
        if self.sending:
            return (f"VBridger 값이 {self.still:g}초 넘게 그대로예요. 얼굴이 카메라(아이폰) 화면 안에 있는지, "
                    "VBridger 화면의 얼굴이 움직이는지 확인해 주세요.")
        return (NO_VALUES + (" 지금 캐릭터는 VTS 자체 트래킹으로 움직이고 있어요." if vts_found else "")
                + " VBridger 화면의 얼굴이 움직이는지, Connect → Start Sending을 눌렀는지 확인해 주세요.")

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
        gone = gone_names(self.names, self.values, self.defaults)
        if not gone:
            self.fit_at, self.changed = self.last, False
        elif not self.changed and self.last - self.fit_at > RECONNECT_SEC:
            self.changed = True
            log("[경고] VBridger 설정이 바뀌어서 표정을 읽을 수 없어요. 설정을 되돌리거나, "
                "[② 녹화·학습] 탭에서 지금 설정으로 다시 녹화하고 학습해 주세요.")
        # VTS가 얼굴을 찾았다고 해도(vts_found) VTS 카메라의 얼굴일 수 있어서 '얼굴 있음'으로 치지 않아요.
        found = self.sending and moving and not gone     # 없어진 값을 0으로 채워 판단하면 엉뚱한 표정이 켜져요
        self.why = "" if found or gone else self._why(vts_found)
        if found:
            if any(w.startswith(NO_VALUES) for w in self.warned):     # 창 아래 로그 줄에 옛 경고가 남아 있지 않게
                log("[안내] 이제 VBridger에서 값이 와요.")
            self.warned = set()
        elif self.why and self.why not in self.warned:   # 같은 까닭은 얼굴이 돌아올 때까지 한 번만 적어요
            self.warned.add(self.why)
            log(f"[경고] {self.why}")
        img = draw_face_glyph(self.defaults, found)
        if not found:
            return img, None
        return img, [self.values.get(n, self.defaults.get(n, 0.0)) for n in self.names]
