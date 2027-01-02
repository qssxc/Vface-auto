"""GUI 공통: 백그라운드 작업 스레드, 미리보기 위젯, 작은 도우미"""
import traceback

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from vts_core import AppError
import gui_theme as theme


# ----------------------------------------------------------------------------
# 백그라운드 작업
# ----------------------------------------------------------------------------
# 프로그램이 만든 모든 백그라운드 작업 목록. 종료할 때 하나라도 돌고 있으면 Qt가 프로그램을 강제 종료해요.
_THREADS = set()


def _track(th):
    _THREADS.add(th)
    th.finished.connect(lambda: _THREADS.discard(th))


def running_threads():
    return [t for t in list(_THREADS) if t.isRunning()]


def stop_all_threads(timeout_ms=8000):
    """모든 작업에 멈춤 신호를 보내고 기다려요. 반환: 그래도 안 끝난 작업 목록."""
    import time
    for t in running_threads():
        if hasattr(t, "stop"):
            t.stop()
    end = time.monotonic() + timeout_ms / 1000
    for t in running_threads():
        t.wait(max(0, int((end - time.monotonic()) * 1000)))
    return running_threads()


class LogBus(QObject):
    line = Signal(str)


class SessionWorker(QThread):
    """카메라/VTS 세션을 별도 스레드에서 한 프레임씩 돌려요."""
    snapshot = Signal(object)
    failed = Signal(str)

    def __init__(self, factory, kind):
        super().__init__()
        _track(self)
        self.factory, self.kind = factory, kind
        self.session = None
        self._stop = False

    def run(self):
        try:
            self.session = self.factory()
            while not self._stop:
                snap = self.session.step()
                if snap is None:
                    break
                self.snapshot.emit(snap)
        except AppError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")
        finally:
            if self.session:
                try:
                    self.session.close()
                except Exception:
                    pass

    def command(self, name, arg=None):
        if self.session:
            self.session.command(name, arg)

    def stop(self):
        self._stop = True


class TaskWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        _track(self)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except AppError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


# ----------------------------------------------------------------------------
# 위젯
# ----------------------------------------------------------------------------
def to_pixmap(img):
    h, w = img.shape[:2]
    q = QImage(img.data, w, h, img.strides[0], QImage.Format_BGR888)
    return QPixmap.fromImage(q.copy())


class Preview(QLabel):
    def __init__(self):
        super().__init__("입력 화면")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(360, 270)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setObjectName("preview")       # 색은 gui_theme QSS
        self._pix = None
        self.badge = ""

    def show_image(self, img, badge="", badge_color="rec"):
        self._pix = to_pixmap(img)
        self.badge, self.badge_color = badge, badge_color
        self._redraw()

    def clear_image(self, text="입력 화면"):
        self._pix = None
        self.setPixmap(QPixmap())
        self.setText(text)

    def resizeEvent(self, e):
        self._redraw()
        super().resizeEvent(e)

    def _redraw(self):
        if self._pix is None:
            return
        pm = self._pix.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if self.badge:
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            f = p.font(); f.setBold(True); f.setPointSize(11); p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(self.badge) + 20
            p.setBrush(theme.qc(self.badge_color)); p.setPen(Qt.NoPen)
            p.drawRoundedRect(10, 10, tw, 28, 6, 6)
            p.setPen(QColor("white")); p.drawText(20, 30, self.badge)
            p.end()
        self.setPixmap(pm)


class Segments(QWidget):
    """탭 안의 작은 탭: 위에 버튼 줄, 아래에 화면 하나씩.
    guard(지금 번호, 갈 번호)가 False를 돌려주면 옮기지 않아요 (예: 녹화 중)."""
    changed = Signal(int)

    def __init__(self, guard=None):
        super().__init__()
        self.guard = guard
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)
        self.bar = QHBoxLayout(); v.addLayout(self.bar)
        self.bar.addStretch(1)
        self.stack = QStackedWidget(); v.addWidget(self.stack, 1)
        self.buttons = []

    def add(self, title, widget):
        i = len(self.buttons)
        b = QPushButton(title); b.setCheckable(True); b.setMinimumHeight(32); b.setChecked(i == 0)
        b.clicked.connect(lambda _=False, k=i: self.set_current(k))
        self.bar.insertWidget(i, b)
        self.buttons.append(b)
        self.stack.addWidget(widget)
        return i

    def current(self):
        return self.stack.currentIndex()

    def set_current(self, i):
        cur = self.current()
        if i != cur and self.guard is not None and not self.guard(cur, i):
            i = cur
        for k, b in enumerate(self.buttons):
            b.setChecked(k == i)
        if i != cur:
            self.stack.setCurrentIndex(i)
            self.changed.emit(i)
        return i == self.current()


# ----------------------------------------------------------------------------
# 학습 결과 판정 (마법사와 메인 창이 같이 써요)
# ----------------------------------------------------------------------------
GOOD = (0.90, 0.05)     # 잡아낸 비율 이상, 착각한 비율 이하 → 좋아요
FAIR = (0.75, 0.12)     # → 괜찮아요. 이보다 낮으면 더 녹화해 주세요


def judge_row(row):
    """검증 결과 한 줄 → {level: good/fair/weak/none, tone, icon, word, advice}"""
    if row is None or row.get("recall") is None:
        return {"level": "none", "tone": "ok", "icon": "✓", "word": "학습했어요",
                "advice": "검증할 데이터가 부족해서 점수는 없어요. [▶ 시작]하기 전에 ‘연습’으로 확인해 보세요."}
    rec = row["recall"] or 0
    fp = max(row.get("fp_talking") or 0, row.get("fp_other") or 0)
    if rec >= GOOD[0] and fp <= GOOD[1]:
        return {"level": "good", "tone": "ok", "icon": "✓", "word": "좋아요", "advice": "잘 구분돼요."}
    if rec < FAIR[0]:
        advice = (f"이 표정을 놓칠 때가 많아요 (잡아낸 비율 {rec * 100:.0f}%). "
                  "조금 더 또렷하게 지어서 더 녹화해 주세요.")
    elif fp > FAIR[1]:
        advice = (f"다른 얼굴을 이 표정으로 착각할 때가 많아요 ({fp * 100:.0f}%). "
                  "평소 얼굴과 더 다르게 지어서 다시 녹화해 주세요.")
    else:
        what = (f"가끔 놓쳐요 (잡아낸 비율 {rec * 100:.0f}%)" if rec < GOOD[0]
                else f"가끔 다른 얼굴에 켜져요 ({fp * 100:.0f}%)")
        return {"level": "fair", "tone": "warn", "icon": "!", "word": "괜찮아요",
                "advice": f"쓸 수는 있어요. {what}. 더 녹화하면 좋아져요."}
    return {"level": "weak", "tone": "bad", "icon": "✗", "word": "더 녹화해 주세요", "advice": advice}


def hline():
    f = QFrame(); f.setObjectName("hline"); f.setFrameShape(QFrame.HLine); return f


def note(text, tone="muted"):
    l = QLabel(text); l.setWordWrap(True); return theme.set_tone(l, tone)




# ----------------------------------------------------------------------------
# 단축키
# ----------------------------------------------------------------------------
def pretty_combo(c):
    """'<ctrl>+<alt>+<shift>+p' → 'Ctrl+Alt+Shift+P'"""
    if not c:
        return ""
    return "+".join(p.strip("<>").capitalize() if p.startswith("<") else p.upper() for p in c.split("+"))


from PySide6.QtWidgets import QLineEdit  # noqa: E402


class KeyCaptureEdit(QLineEdit):
    """클릭한 뒤 키 조합을 누르면 등록돼요. 값은 pynput 형식('<ctrl>+<alt>+p')으로 보관."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setPlaceholderText("클릭한 뒤 키 조합을 누르세요")
        self.combo = ""
        self.capturing = False

    def set_combo(self, c):
        self.combo = c or ""
        self.setText(pretty_combo(self.combo))

    def focusInEvent(self, e):
        self.capturing = True
        self.setText("")
        self.setPlaceholderText("키 조합을 누르세요… (Esc: 취소, Backspace: 지우기)")
        theme.set_flag(self, "capturing", True)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self.capturing = False
        self.setPlaceholderText("클릭한 뒤 키 조합을 누르세요")
        theme.set_flag(self, "capturing", False)
        self.setText(pretty_combo(self.combo))
        super().focusOutEvent(e)

    def keyPressEvent(self, e):
        k, mods = e.key(), e.modifiers()
        if k in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
            return  # 조합키만 누른 상태: 기다리기
        if k == Qt.Key_Escape:
            self.clearFocus(); return
        if k in (Qt.Key_Backspace, Qt.Key_Delete):
            self.combo = ""; self.changed.emit(); self.clearFocus(); return
        key = None
        if Qt.Key_A <= k <= Qt.Key_Z:
            key = chr(k).lower()
        elif Qt.Key_0 <= k <= Qt.Key_9:
            key = chr(k)
        elif Qt.Key_F1 <= k <= Qt.Key_F24:
            key = f"<f{k - Qt.Key_F1 + 1}>"
        else:
            vk = e.nativeVirtualKey()  # Shift+숫자처럼 기호로 바뀐 경우 (윈도우 가상 키 코드)
            if 0x30 <= vk <= 0x39:
                key = chr(vk)
            elif 0x41 <= vk <= 0x5A:
                key = chr(vk).lower()
        if key is None:
            self.setText("지원하지 않는 키예요. 글자·숫자·F키를 써 주세요")
            return
        parts = []
        if mods & Qt.ControlModifier:
            parts.append("<ctrl>")
        if mods & Qt.AltModifier:
            parts.append("<alt>")
        if mods & Qt.ShiftModifier:
            parts.append("<shift>")
        if mods & Qt.MetaModifier:
            parts.append("<cmd>")
        if not parts and not key.startswith("<f"):
            self.setText("글자·숫자는 Ctrl/Alt/Shift와 함께 눌러 주세요 (방송 중 채팅과 겹치지 않게)")
            return
        self.combo = "+".join(parts + [key])
        self.changed.emit()
        self.clearFocus()


# ----------------------------------------------------------------------------
# VTS 연결 상태 주기 확인 · 쉬운 오류 문구
# ----------------------------------------------------------------------------
class StatusWatcher(QThread):
    """3초마다 VTS API가 켜져 있는지 확인 (인증 없이, 가볍게)."""
    status = Signal(object)

    def __init__(self, get_vcfg, every=3.0):
        super().__init__()
        _track(self)
        self.get_vcfg, self.every = get_vcfg, every
        self._stop = False

    def run(self):
        import time
        import vts_core as core
        while not self._stop:
            try:
                st = core.vts_api_state(self.get_vcfg())
            except Exception as e:
                st = {"ok": False, "error": str(e)}
            self.status.emit(st)
            end = time.monotonic() + self.every
            while not self._stop and time.monotonic() < end:
                time.sleep(0.1)

    def stop(self):
        self._stop = True


FRIENDLY = [
    # OBS 오류는 VTS 연결 오류(10061 등)와 섞이지 않게 먼저 봐요
    (("OBS 비밀번호",),
     "OBS 비밀번호를 확인해 주세요.",
     "OBS 메뉴 [도구 → WebSocket 서버 설정 → 연결 정보 표시]에서 비밀번호를 복사해 [설정]의 OBS 비밀번호 칸에 넣어 주세요."),
    (("OBS WebSocket",),
     "OBS에 연결하지 못했어요.",
     "OBS가 켜져 있는지, OBS 메뉴 [도구 → WebSocket 서버 설정]에서 ‘WebSocket 서버 사용’이 켜져 있는지, "
     "포트 번호(기본 4455)가 [설정]과 같은지 확인해 주세요. OBS 화면을 안 쓰려면 [설정]에서 체크를 끄면 돼요."),
    (("10061", "Connection refused", "연결할 수 없어요", "ConnectionRefused"),
     "VTube Studio에 연결할 수 없어요.",
     "VTube Studio가 켜져 있는지, VTS 설정의 ‘Start API (allow plugins)’가 켜져 있는지 확인해 주세요. "
     "포트 번호를 바꿨다면 [설정] → 고급에서 같은 번호로 맞춰 주세요."),
    (("vcomp140", "Failed to load dynlib", "DLL load failed"),
     "학습에 필요한 윈도우 구성 요소를 불러오지 못했어요.",
     "1) 프로그램 파일이 빠졌을 수 있어요. 최신 버전 zip을 다시 받아서 새 폴더에 모두 풀어 주세요. "
     "쓰던 config.json과 data 폴더를 새 폴더로 옮기면 녹화와 설정을 이어서 쓸 수 있어요.  "
     "2) 그래도 같으면 'Microsoft Visual C++ 재배포 가능 패키지(x64)'를 설치하고 다시 켜 주세요: "
     "https://aka.ms/vs/17/release/vc_redist.x64.exe  "
     "3) 그래도 같으면 도움말 → [문제 보고용 정보 복사] 내용을 보내 주세요."),
    (("developer name", "plugin name"),
     "VTube Studio가 이 도구의 플러그인 이름을 거부했어요.",
     "[설정] → 고급 설정의 JSON에서 \"vts\"의 plugin_name·plugin_developer가 3~32자인지 확인해 주세요. "
     "잘 모르겠으면 프로그램 폴더의 config.json을 지우고 다시 실행하면 기본값으로 돌아가요."),
    (("timed out", "timeout", "TimeoutError"),
     "VTube Studio가 응답하지 않아요.",
     "VTS에 허용 창이 떠 있는지 확인하고 ‘Allow’를 눌러 주세요. VTS가 멈춰 있으면 다시 켜 주세요."),
    (("PermissionError", "Permission denied", "액세스", "Access is denied"),
     "파일을 저장할 수 없어요.",
     "프로그램 폴더가 쓰기 금지 위치(예: C:\\Program Files)에 있으면 바탕화면이나 문서 폴더로 옮겨 주세요. "
     "다른 프로그램이 파일을 열고 있지 않은지도 확인해 주세요."),
    (("No space left", "디스크 공간"),
     "디스크 공간이 부족해요.",
     "방송 녹화 폴더(data\\…\\streams)에서 오래된 녹화를 지우거나 공간을 확보해 주세요."),
    (("face_landmarker", "MediaPipe 얼굴 모델"),
     "웹캠용 얼굴 모델을 받지 못했어요.",
     "인터넷 연결을 확인해 주세요. [설정]에서 입력을 ‘VTube Studio 트래킹’으로 바꾸면 이 파일이 필요 없어요."),
]


def friendly_error(msg):
    """(제목, 할 일, 자세한 내용 or None). 알 수 없는 오류는 첫 줄만 보여주고 나머지는 자세히 보기로."""
    for keys, title, todo in FRIENDLY:
        if any(k.lower() in msg.lower() for k in keys):
            return title, todo, msg
    first, _, rest = msg.partition("\n\n")
    if "Traceback" in msg or "Error" in first and not any("\uac00" <= ch <= "\ud7a3" for ch in first):
        return ("예상치 못한 문제가 생겼어요.",
                "도움말 → [문제 보고용 정보 복사]를 눌러 개발자에게 보내 주세요. 다시 시도하면 될 때도 있어요.", msg)
    return first.split("\n")[0], "\n".join(first.split("\n")[1:]), (msg if rest else None)
