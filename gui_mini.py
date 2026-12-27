"""방송용 작은 창(항상 위)과 알림 영역(트레이) 아이콘.

둘 다 방송 화면·캡처와 꼬일 수 있어서 **기본은 꺼져 있어요** (설정 → 화면, config의 ui.mini_window / ui.tray).
- 작은 창: 실행을 시작할 때 떠요. 상태 한 줄 + 시작/정지·일시정지·모두 끄기·큰 창. 닫으면 다음 시작 때 다시 떠요.
- 트레이: 아이콘에 지금 상태가 보이고, 오른쪽 클릭 메뉴로 시작/정지·일시정지·모두 끄기·창 열기·끝내기.
  창을 닫으면 프로그램이 끝나요 (트레이로 숨지 않아요).
메인 창(MainWindow)의 toggle_run, worker.command, show_main, close를 불러서 움직여요.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QPushButton, QStyle, QSystemTrayIcon, QVBoxLayout,
                               QWidget)

import gui_theme as theme
from vface.hotkeys import ACTION_NAMES as ACTION_LABELS


def _command(main, act):
    if main.worker and main.worker.kind == "live":
        main.worker.command(act)


class MiniWindow(QWidget):
    """방송 중에 쓰는 작은 창 (항상 위)"""

    def __init__(self, main):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.main = main
        self.setWindowTitle("VTS Auto 작은 창")
        v = QVBoxLayout(self); v.setContentsMargins(10, 8, 10, 8); v.setSpacing(4)
        self.lbl_status = QLabel("멈춤")
        f = self.lbl_status.font(); f.setPointSize(12); f.setBold(True); self.lbl_status.setFont(f)
        self.lbl_status.setWordWrap(True)
        self.lbl_sub = theme.set_tone(QLabel(""), "muted"); self.lbl_sub.setWordWrap(True)
        v.addWidget(self.lbl_status); v.addWidget(self.lbl_sub)
        row = QHBoxLayout(); row.setSpacing(4)
        self.btn_run = QPushButton("▶ 시작"); self.btn_run.clicked.connect(main.toggle_run)
        self.btn_pause = QPushButton(ACTION_LABELS["pause"])
        self.btn_pause.clicked.connect(lambda: _command(main, "pause"))
        self.btn_release = QPushButton(ACTION_LABELS["release_all"])
        self.btn_release.clicked.connect(lambda: _command(main, "release_all"))
        self.btn_main = QPushButton("큰 창"); self.btn_main.clicked.connect(main.show_main)
        for b in (self.btn_run, self.btn_pause, self.btn_release, self.btn_main):
            row.addWidget(b)
        v.addLayout(row)
        self.set_state("멈춤", "", "", False)
        self.resize(360, 0)

    def set_state(self, text, tone, sub, running):
        self.lbl_status.setText(text); theme.set_tone(self.lbl_status, tone)
        self.lbl_sub.setText(sub); self.lbl_sub.setVisible(bool(sub))
        self.btn_run.setText("■ 정지" if running else "▶ 시작")
        self.btn_pause.setEnabled(running); self.btn_release.setEnabled(running)
        # 글이 두 줄이 돼도 창 높이는 저절로 안 늘어나서 아래가 잘려요. 다시 줄이지는 않아요 (얼굴이 들락날락할 때 창이 들썩여요)
        need = self.layout().totalHeightForWidth(self.width())
        if need > self.height():
            self.resize(self.width(), need)


class Tray(QSystemTrayIcon):
    """알림 영역 아이콘과 메뉴"""

    def __init__(self, main):
        icon = main.windowIcon()
        if icon.isNull():
            icon = main.style().standardIcon(QStyle.SP_ComputerIcon)
        super().__init__(icon, main)
        self.main = main
        m = QMenu()
        self.act_run = m.addAction("▶ 시작", main.toggle_run)
        self.act_pause = m.addAction(ACTION_LABELS["pause"], lambda: _command(main, "pause"))
        self.act_release = m.addAction(ACTION_LABELS["release_all"], lambda: _command(main, "release_all"))
        m.addSeparator()
        m.addAction("창 열기", main.show_main)
        m.addAction("끝내기", main.close)
        self.menu = m        # 메뉴가 사라지지 않게 잡아 둬요
        self.setContextMenu(m)
        self.activated.connect(self._activated)
        self.set_state("멈춤", "", "", False)

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.main.show_main()

    def set_state(self, text, tone, sub, running):
        self.setToolTip(f"VTS Auto Expression — {text}"[:120])
        self.act_run.setText("■ 정지" if running else "▶ 시작")
        self.act_pause.setEnabled(running); self.act_release.setEnabled(running)


def tray_available():
    return QSystemTrayIcon.isSystemTrayAvailable()
