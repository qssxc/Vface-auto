"""화면 색과 스타일을 한곳에서 관리해요 (밝게 / 어둡게 / 윈도우 설정 따르기).

- 색은 이름으로 써요: c("ok"), c("warn") … 직접 "#2e9e5b"처럼 적지 않아요.
- 글자 색은 위젯에 tone을 붙여요: set_tone(label, "muted"). 테마를 바꾸면 QSS가 알아서 다시 칠해요.
- 직접 그리는 위젯(막대, 미리보기 배지)은 그릴 때마다 c()를 읽어서 바로 바뀌어요.
- 서식 문구(<span style='color:…'>)는 c()로 만들고, 테마가 바뀌면 다시 만들어요 (changed 신호).
"""
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory

MODES = {"system": "윈도우 설정 따르기 (추천)", "light": "밝게", "dark": "어둡게"}

PALETTES = {
    "light": {
        "text": "#202124", "strong": "#333333", "body": "#4a4a4a", "muted": "#666666", "faint": "#8a8a8a",
        "ok": "#2e9e5b", "warn": "#d98a00", "bad": "#d33333", "accent": "#2d6cdf", "rec": "#e04848",
        "card": "#f6f7fb", "card_soft": "#fbfbfb", "card_border": "#e1e3ea", "line": "#dddddd",
        "track": "#ececef", "preview": "#1e1e22", "preview_text": "#888888",
        "ok_bg": "#e3f4e8", "bad_bg": "#fde7e5", "focus_bg": "#eef4ff",
        "bar": "#5b8def", "bar_active": "#f0b429", "bar_driver": "#9b7fe6", "bar_block": "#9aa0a6",
        "bar_param": "#3fb47c", "bar_mid": "#999999", "threshold": "#d33333",
        "glyph_line": "#d6dbe4", "glyph_point": "#f7b23f", "glyph_dim": "#5c5f66",
    },
    "dark": {
        "text": "#e6e7ea", "strong": "#dcdde1", "body": "#c4c6cc", "muted": "#a2a5ad", "faint": "#7d818a",
        "ok": "#4cc47e", "warn": "#f0a83a", "bad": "#ff6b6b", "accent": "#6c9dff", "rec": "#ff5c5c",
        "card": "#26282d", "card_soft": "#24262a", "card_border": "#3a3d44", "line": "#3a3d44",
        "track": "#33363c", "preview": "#121316", "preview_text": "#7d818a",
        "ok_bg": "#1f3d2b", "bad_bg": "#4a2326", "focus_bg": "#23324d",
        "bar": "#5b8def", "bar_active": "#f0b429", "bar_driver": "#9b7fe6", "bar_block": "#6b7078",
        "bar_param": "#3fb47c", "bar_mid": "#7d818a", "threshold": "#ff6b6b",
        "glyph_line": "#ced3dc", "glyph_point": "#f7b23f", "glyph_dim": "#4f525a",
    },
}
TONES = ("text", "strong", "body", "muted", "faint", "ok", "warn", "bad", "accent", "rec")

_state = {"mode": None, "dark": False, "native_style": None}


class _Notifier(QObject):
    changed = Signal()      # 테마가 바뀌었어요 (서식 문구를 다시 만들 때 써요)


notifier = _Notifier()


def is_dark():
    return _state["dark"]


def c(name):
    """지금 테마의 색 (#rrggbb)"""
    return PALETTES["dark" if _state["dark"] else "light"][name]


def qc(name):
    return QColor(c(name))


def span(text, tone, bold=False):
    """서식 문구용: 색 있는 글자"""
    t = f"<b>{text}</b>" if bold else text
    return f"<span style='color:{c(tone)}'>{t}</span>"


def set_tone(w, tone):
    """위젯 글자 색을 이름으로 정해요 (빈 값이면 기본 글자 색). 테마를 바꾸면 따라 바뀌어요."""
    if (w.property("tone") or "") == (tone or ""):
        return w
    w.setProperty("tone", tone or "")
    st = w.style()
    st.unpolish(w); st.polish(w)
    w.update()
    return w


def set_flag(w, name, on):
    """QSS용 표시 (예: invalid, capturing)를 켜고 꺼요."""
    if bool(w.property(name)) == bool(on):
        return w
    w.setProperty(name, bool(on))
    st = w.style()
    st.unpolish(w); st.polish(w)
    return w


def system_is_dark(app=None):
    app = app or QApplication.instance()
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:      # Qt 6.5 이전
        return app.palette().color(QPalette.Window).lightness() < 128


def resolve(mode):
    mode = mode if mode in MODES else "system"
    return system_is_dark() if mode == "system" else mode == "dark"


def _dark_palette():
    p = QPalette()
    P = PALETTES["dark"]
    roles = {
        QPalette.Window: "#202226", QPalette.WindowText: P["text"], QPalette.Base: "#17181b",
        QPalette.AlternateBase: "#26282d", QPalette.ToolTipBase: "#2b2d33", QPalette.ToolTipText: P["text"],
        QPalette.Text: P["text"], QPalette.Button: "#2c2e34", QPalette.ButtonText: P["text"],
        QPalette.BrightText: "#ffffff", QPalette.Highlight: "#3d6fd6", QPalette.HighlightedText: "#ffffff",
        QPalette.Link: P["accent"], QPalette.LinkVisited: "#a98bff", QPalette.PlaceholderText: P["faint"],
        QPalette.Light: "#3a3d44", QPalette.Midlight: "#33363c", QPalette.Mid: "#2a2c31",
        QPalette.Dark: "#141518", QPalette.Shadow: "#000000",
    }
    for role, col in roles.items():
        p.setColor(role, QColor(col))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor("#6b6f76"))
    p.setColor(QPalette.Disabled, QPalette.Button, QColor("#25272b"))
    return p


def stylesheet():
    tones = "\n".join(f'QLabel[tone="{t}"], QCheckBox[tone="{t}"] {{ color: {c(t)}; }}' for t in TONES)
    return f"""
{tones}
QFrame#card {{ background: {c("card")}; border: 1px solid {c("card_border")}; border-radius: 10px; }}
QFrame#card[soft="true"] {{ background: {c("card_soft")}; }}
QFrame#mcard {{ background: {c("card")}; border: 1px solid {c("card_border")}; border-radius: 10px; }}
QFrame#nextbar {{ background: {c("card")}; border: 1px solid {c("card_border")}; border-radius: 8px; }}
QFrame#hline {{ color: {c("line")}; background: {c("line")}; border: none; max-height: 1px; }}
QLabel#preview {{ background: {c("preview")}; color: {c("preview_text")}; border-radius: 8px; }}
QLineEdit[invalid="true"] {{ background: {c("bad_bg")}; }}
QLineEdit[capturing="true"] {{ background: {c("focus_bg")}; }}
QPushButton[primary="true"] {{ background: {c("accent")}; color: white; border: none; border-radius: 6px; padding: 0 16px; }}
QPushButton[primary="true"]:hover {{ background: {QColor(c("accent")).lighter(112).name()}; }}
QPushButton[primary="true"]:disabled {{ background: {c("track")}; color: {c("faint")}; }}
"""


def apply(mode, app=None, force=False):
    """테마를 적용해요. mode: system / light / dark. 바뀐 게 없으면 아무것도 안 해요."""
    app = app or QApplication.instance()
    if app is None:
        return
    mode = mode if mode in MODES else "system"
    dark = resolve(mode)
    if not force and _state["mode"] == mode and _state["dark"] == dark:
        return
    if _state["native_style"] is None:
        _state["native_style"] = app.style().objectName()
        try:  # 윈도우 설정이 바뀌면 '윈도우 설정 따르기'일 때 같이 바꿔요
            app.styleHints().colorSchemeChanged.connect(lambda *_: _state["mode"] == "system" and apply("system"))
        except AttributeError:
            pass
    _state["mode"], _state["dark"] = mode, dark
    if dark:
        # 윈도우 기본 스타일은 어두운 색을 제대로 못 그려요 → Fusion
        app.setStyle(QStyleFactory.create("Fusion"))
        app.setPalette(_dark_palette())
    else:
        st = QStyleFactory.create(_state["native_style"] or "Fusion") or QStyleFactory.create("Fusion")
        app.setStyle(st)
        app.setPalette(st.standardPalette())
    app.setStyleSheet(stylesheet())
    _glyph_colors()
    notifier.changed.emit()


def _glyph_colors():
    """VTS·VBridger 입력의 얼굴 그림도 미리보기 칸 색에 맞춰요."""
    try:
        from vface.inputs import glyph
    except Exception:
        return
    glyph.set_colors(bg=c("preview"), line=c("glyph_line"), point=c("glyph_point"), dim=c("glyph_dim"))


def current_mode():
    return _state["mode"] or "system"
