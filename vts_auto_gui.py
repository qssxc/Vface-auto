#!/usr/bin/env python3
"""VTS Auto Expression v5 — GUI (PySide6)"""
import copy
import json
import os
import sys
import traceback
import webbrowser
from pathlib import Path

from vface import winlibs
winlibs.preload()          # Qt보다 먼저: 학습 라이브러리 DLL (윈도우 exe에서만)

from PySide6.QtCore import QObject, QThread, Qt, QTimer, Signal, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMenu, QToolButton, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QSplitter, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

import gui_theme as theme
import vts_core as core
from vts_core import AppError
from gui_common import (LogBus, Preview, Segments, SessionWorker, StatusWatcher, TaskWorker, friendly_error, hline,
                        judge_row, note, pretty_combo, to_pixmap)

SOURCE_LABELS = {"vts": "VTube Studio 트래킹", "vbridger": "VBridger", "webcam": "웹캠 (MediaPipe)"}
ACTION_LABELS = {"pause": "일시정지", "mark": "표시", "release_all": "모두 끄기", "toggle_triggers": "표정 on/off 전환"}
# 막대 색은 gui_theme의 이름으로: bar / bar_active / bar_driver / bar_block / bar_param


def short_list(names, n=4):
    """이름 몇 개만 보여 주고 나머지는 '외 N개'로"""
    return ", ".join(names[:n]) + (f" 외 {len(names) - n}개" if len(names) > n else "")


class BarList(QWidget):
    """이름 + 막대 목록. mode='prob'(0~1, 기준선) 또는 'param'(가운데 기준 ±). 색은 테마 이름 (bar, bar_active …)"""

    def __init__(self, mode="prob"):
        super().__init__()
        self.mode = mode
        self.rows = []  # (name, value, color, note) / param: (name, value, lo, hi, dv)
        self.threshold = None
        self.empty_text = "(없음)"
        self.setMinimumHeight(40)

    def set_rows(self, rows, threshold=None):
        self.rows, self.threshold = rows, threshold
        self.setMinimumHeight(max(40, 26 * len(rows) + 8))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W = self.width()
        name_w, x0 = 130, 136
        bw = max(60, W - x0 - 70)
        if not self.rows:
            p.setPen(theme.qc("faint")); p.drawText(8, 22, self.empty_text)
        for i, r in enumerate(self.rows):
            y = 4 + i * 26
            p.setPen(theme.qc("strong"))
            p.drawText(4, y, name_w, 20, Qt.AlignVCenter | Qt.AlignLeft, r[0])
            p.setPen(Qt.NoPen); p.setBrush(theme.qc("track"))
            p.drawRoundedRect(x0, y + 3, bw, 14, 4, 4)
            if self.mode == "prob":
                _, v, color, note = r[:4]
                th = r[4] if len(r) > 4 and r[4] is not None else self.threshold   # 표정마다 다른 켜짐 기준
                p.setBrush(theme.qc(color))
                p.drawRoundedRect(x0, y + 3, int(bw * max(0, min(1, v))), 14, 4, 4)
                if th is not None:
                    tx = x0 + int(bw * th)
                    p.setPen(theme.qc("threshold")); p.drawLine(tx, y, tx, y + 20)
                p.setPen(theme.qc("body"))
                p.drawText(x0 + bw + 6, y, 64, 20, Qt.AlignVCenter, note or f"{v * 100:.0f}%")
            else:
                _, v, lo, hi, dv = r
                span = max(abs(hi - dv), abs(lo - dv), 1e-6)
                mid = x0 + bw // 2
                x = mid + int((v - dv) / span * bw / 2)
                p.setBrush(theme.qc("bar_param"))
                p.drawRect(min(mid, x), y + 3, abs(x - mid), 14)
                p.setPen(theme.qc("bar_mid")); p.drawLine(mid, y + 1, mid, y + 19)
                p.setPen(theme.qc("body"))
                p.drawText(x0 + bw + 6, y, 64, 20, Qt.AlignVCenter, f"{v:+.1f}")
        p.end()


# ----------------------------------------------------------------------------
# 메인 창
# ----------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"VTS Auto Expression v{core.APP_VERSION}")
        self.watcher = None
        self.resize(1180, 800)
        self.bus = LogBus()
        self.bus.line.connect(self._append_log)
        theme.notifier.changed.connect(self._theme_changed)
        core.set_log_handler(self.bus.line.emit)
        self.worker = None
        self.task = None
        self.last_review = None
        self.cfg = None
        self.mini = None        # 방송용 작은 창 (설정에서 켰을 때만)
        self.tray = None        # 알림 영역 아이콘 (설정에서 켰을 때만)
        self._run_state = ("멈춤", "", "", False)
        self.practice = None    # 마지막 연습: {"seen": 켜진 표정, "all": 켤 수 있는 표정, "ran": 시작했는지}
        self._go_real = False   # 연습이 멈추면 바로 실제로 시작
        self._build()
        self.reload_config()
        self.start_tab()
        self.watcher = StatusWatcher(lambda: dict(self.cfg["vts"]) if self.cfg else {"host": "localhost", "port": 8001})
        self.watcher.status.connect(self._on_vts_status)
        self.watcher.start()
        if self.cfg and not self.cfg.get("setup_done") and not core.MODEL_PATH.exists():
            QTimer.singleShot(400, self.open_wizard)  # 첫 실행이면 마법사부터
        self.lbl_info.setToolTip("")

    # ---------------------------------------------------------------- 레이아웃
    def _build(self):
        root = QWidget(); self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(10, 8, 10, 8)
        top = QHBoxLayout()
        title = QLabel("VTS Auto Expression"); f = title.font(); f.setPointSize(15); f.setBold(True); title.setFont(f)
        ver = theme.set_tone(QLabel(f"v{core.APP_VERSION}"), "faint")
        self.lbl_info = QLabel(); self.lbl_info.setTextFormat(Qt.RichText)
        self.lbl_info.linkActivated.connect(self._chip_clicked)
        top.addWidget(title); top.addWidget(ver); top.addSpacing(16); top.addWidget(self.lbl_info); top.addStretch(1)
        self.btn_wizard = QPushButton("처음 설정 마법사"); self.btn_wizard.clicked.connect(self.open_wizard)
        top.addWidget(self.btn_wizard)
        self.btn_help = QToolButton(); self.btn_help.setText("도움말 ▾"); self.btn_help.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self)
        m.addAction("문제 보고용 정보 복사", self.copy_diagnostics)
        m.addAction("로그 폴더 열기", lambda: self._open_folder(core.log_dir()))
        m.addAction("설명서(README) 열기", self._open_readme)
        m.addSeparator()
        m.addAction("버전 정보", lambda: QMessageBox.information(
            self, "버전 정보", f"VTS Auto Expression v{core.APP_VERSION}\n\n설정·데이터 위치:\n{core.APP_DIR}"))
        self.btn_help.setMenu(m)
        top.addWidget(self.btn_help)
        self.vts_state = None
        v.addLayout(top)
        # 다음에 할 일 (상태를 보고 하나만 골라 보여 줘요)
        self.next_bar = QFrame(); self.next_bar.setObjectName("nextbar")
        nb = QHBoxLayout(self.next_bar); nb.setContentsMargins(10, 5, 10, 5)
        self.lbl_next = QLabel(); self.lbl_next.setTextFormat(Qt.RichText)
        self.lbl_next.linkActivated.connect(self._next_clicked)
        self.lbl_next.setWordWrap(True)
        nb.addWidget(self.lbl_next, 1)
        # 방송할 때마다 쓰는 버튼이라 어느 탭에서든 같은 자리에 둬요
        self.btn_run = QPushButton("▶ 시작"); self.btn_run.setMinimumHeight(40); self.btn_run.setMinimumWidth(150)
        f = self.btn_run.font(); f.setPointSize(11); f.setBold(True); self.btn_run.setFont(f)
        self.btn_run.setEnabled(False)
        self.btn_run.clicked.connect(self.run_clicked)
        nb.addWidget(self.btn_run)
        v.addWidget(self.next_bar)
        self.next_step = None

        split = QSplitter(Qt.Vertical); v.addWidget(split, 1)
        self.tabs = QTabWidget(); split.addWidget(self.tabs)
        self.logbox = QPlainTextEdit(); self.logbox.setReadOnly(True); self.logbox.setMaximumBlockCount(3000)
        mono = QFont("Consolas" if sys.platform == "win32" else "monospace"); mono.setStyleHint(QFont.Monospace)
        self.logbox.setFont(mono)
        split.addWidget(self.logbox); split.setSizes([700, 140])
        self.logbox.setVisible(False)   # 평소에는 접어 두고, 오류가 나면 펼쳐요
        # 로그 줄: 마지막 한 줄 + 펼치기 버튼
        lb = QHBoxLayout(); lb.setContentsMargins(0, 2, 0, 0)
        self.lbl_last_log = theme.set_tone(QLabel(""), "faint")
        self.lbl_last_log.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # 긴 로그가 창을 넓히지 않게
        self.btn_log = QToolButton(); self.btn_log.setCheckable(True); self.btn_log.setAutoRaise(True)
        self.btn_log.toggled.connect(self.show_log)
        lb.addWidget(self.lbl_last_log, 1); lb.addWidget(self.btn_log)
        v.addLayout(lb)
        self.show_log(False)
        for s in self.__dict__.pop("_early_log", []):
            self._append_log(s)

        from editor import ExpressionEditor
        self.editor = ExpressionEditor()
        self.editor.want_vts.connect(self.load_vts_for_editor)
        self.editor.saved.connect(lambda cfg: self.reload_config(keep_editor=True))
        self.editor.want_train.connect(self.train)
        self.tab_run, self.tab_rec, self.tab_mine = self._tab_run(), self._tab_record(), self._tab_stream()
        self.tab_settings = self._tab_settings()
        # 쓰는 순서대로: 표정 정하기 → 녹화·학습 → 실행 → (방송 녹화로 데이터 늘리기) → 설정
        self.tabs.addTab(self.editor, "① 표정·움직임")
        self.tabs.addTab(self.tab_rec, "② 녹화·학습")
        self.tabs.addTab(self.tab_run, "③ ▶ 실행")
        self.tabs.addTab(self.tab_mine, "방송 녹화·후보")
        self.tabs.addTab(self.tab_settings, "설정")
        self._prev_tab = 0
        self.vts_info = None
        self.tabs.currentChanged.connect(self._tab_changed)

    def _tab_run(self):
        w = QWidget(); h = QHBoxLayout(w)
        self.run_preview = Preview(); h.addWidget(self.run_preview, 3)
        side = QVBoxLayout(); h.addLayout(side, 2)
        self.run_status = QLabel("멈춤"); f = self.run_status.font(); f.setPointSize(13); f.setBold(True)
        self.run_status.setFont(f); side.addWidget(self.run_status)
        self.run_sub = theme.set_tone(QLabel(""), "muted"); self.run_sub.setWordWrap(True)
        side.addWidget(self.run_sub)
        # 안내 카드: 연습 중 → [실제로 실행하기], 실행 중 → 방송하는 동안 켜 두기
        self.guide = QFrame(); self.guide.setObjectName("card")
        gv = QVBoxLayout(self.guide); gv.setContentsMargins(12, 10, 12, 10)
        self.lbl_guide = QLabel(""); self.lbl_guide.setWordWrap(True)
        f = self.lbl_guide.font(); f.setPointSize(11); f.setBold(True); self.lbl_guide.setFont(f)
        self.lbl_guide_sub = note("", "body")
        self.btn_real = QPushButton("실제로 실행하기 →"); self.btn_real.setMinimumHeight(40)
        self.btn_real.clicked.connect(self.run_real)
        for x in (self.lbl_guide, self.lbl_guide_sub, self.btn_real):
            gv.addWidget(x)
        self.guide.setVisible(False)
        side.addWidget(self.guide)
        row = QHBoxLayout()
        self.btn_pause = QPushButton("⏸ 일시정지")
        self.btn_release = QPushButton("■ 모두 끄기")
        self.btn_mark = QPushButton("★ 표시")
        self.btn_mark.setToolTip("방송도 녹화 중일 때, 나중에 후보 찾기에서 볼 장면에 표시해요")
        self.run_cmd_btns = [self.btn_pause, self.btn_release, self.btn_mark]
        for b, act in zip(self.run_cmd_btns, ("pause", "release_all", "mark")):
            b.setEnabled(False)
            b.clicked.connect(lambda _=False, a=act: self.worker and self.worker.command(a))
            row.addWidget(b, 1)
        side.addLayout(row)
        # 실행 옵션: 표정 on/off는 실행 중에도 바꿀 수 있고, 나머지는 시작 전에만
        opts = QHBoxLayout()
        self.chk_triggers = QCheckBox("표정 켜고 끄기")
        self.chk_triggers.setToolTip("끄면 꼬리·귀 같은 움직임만 해요. 실행 중에도 바꿀 수 있고, 다음 실행에도 기억해요.")
        self.chk_triggers.toggled.connect(self._triggers_picked)
        self.chk_log = QCheckBox("방송도 녹화")
        self.chk_log.setToolTip("실행하면서 방송 녹화도 해요. 나중에 [방송 녹화·후보] 탭에서 후보 찾기에 써요.")
        self.chk_dry = QCheckBox("연습 (VTS는 안 움직여요)")
        self.chk_dry.setToolTip("막대만 보면서 표정이 잘 잡히는지 확인해요. 방송할 때는 꺼 주세요.")
        self.chk_dry.toggled.connect(lambda _on: self._render_next())
        for c in (self.chk_triggers, self.chk_log, self.chk_dry):
            opts.addWidget(c)
        opts.addStretch(1)
        side.addLayout(opts)
        self.lbl_hotkeys = note(""); side.addWidget(self.lbl_hotkeys)
        self.lbl_run_hint = note("", "warn"); self.lbl_run_hint.setTextFormat(Qt.RichText)
        self.lbl_run_hint.linkActivated.connect(self._next_clicked)
        side.addWidget(self.lbl_run_hint)
        side.addWidget(hline())
        side.addWidget(QLabel("<b>표정</b>  (빨간 선 = 켜지는 기준)"))
        self.bars_prob = BarList("prob"); side.addWidget(self.bars_prob)
        self.bars_prob.empty_text = "위쪽 [▶ 시작]을 누르면 표정마다 막대가 움직여요"
        side.addWidget(QLabel("<b>파라미터</b>  (꼬리·귀 등)"))
        self.bars_param = BarList("param"); side.addWidget(self.bars_param)
        self.bars_param.empty_text = "꼬리·귀 움직임은 [① 표정·움직임] 탭에서 추가해요"
        side.addStretch(1)
        return w

    def _tab_record(self):
        """② 녹화·학습: [표정 녹화] [학습] 두 화면"""
        from wizard import RecordPage
        self.rec_seg = Segments(guard=self._rec_seg_guard)
        # A. 표정 녹화 (마법사와 같은 안내 녹화)
        pa = QWidget(); va = QVBoxLayout(pa); va.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.btn_rec_on = QPushButton("입력 켜기"); self.btn_rec_on.setMinimumHeight(32); self.btn_rec_on.clicked.connect(self.toggle_rec_page)
        self.btn_rec_train = QPushButton("학습하기 →"); self.btn_rec_train.setMinimumHeight(32); self.btn_rec_train.clicked.connect(self._rec_train)
        top.addWidget(self.btn_rec_on)
        top.addWidget(note("입력을 켠 뒤 오른쪽 목록에서 표정을 고르고 [녹화 시작]을 누르세요. 3초 뒤 녹화가 시작되고, 막대가 다 차면 자동으로 멈춰요."), 1)
        top.addWidget(self.btn_rec_train)
        va.addLayout(top)
        shim = type("RecShim", (), {})()
        shim.cfg = None
        shim.update_nav = lambda: None
        self.rec_shim = shim
        self.rec_page = RecordPage(shim)
        self.rec_page.recounted.connect(self.refresh_all)
        self.rec_page.done_text = "모든 표정을 녹화했어요! 오른쪽 위 <b>[학습하기 →]</b>를 눌러 주세요."
        va.addWidget(self.rec_page, 1)
        self.rec_seg.add("① 표정 녹화", pa)
        # B. 학습
        self.tab_train = self._tab_train()
        self.rec_seg.add("② 학습", self.tab_train)
        return self.rec_seg

    def _rec_seg_guard(self, cur, new):
        """표정 녹화 화면에서 나갈 때: 녹화 중이면 막고, 입력만 켜져 있으면 꺼요."""
        if cur == 0 and self.rec_running():
            if self.rec_page.recording or self.rec_page.count_left:
                self.error("녹화 중이에요. 녹화가 끝난 뒤 옮겨 주세요.", "알림")
                return False
            self.rec_page.leave(); self._rec_ui()
        return True

    def show_train(self):
        """녹화·학습 탭의 [학습] 화면으로"""
        self.tabs.setCurrentWidget(self.tab_rec)
        return self.rec_seg.set_current(1)

    def _tab_stream(self):
        """방송 녹화·후보: [방송 녹화] [후보 찾기] 두 화면"""
        self.stream_seg = Segments()
        pb = QWidget(); h = QHBoxLayout(pb); h.setContentsMargins(0, 0, 0, 0)
        self.rec_preview = Preview(); h.addWidget(self.rec_preview, 3)
        side = QVBoxLayout(); h.addLayout(side, 2)
        side.addWidget(note("방송하는 동안 켜 두면 나중에 [후보 찾기]에서 비슷한 표정을 찾아 학습 데이터를 늘릴 수 있어요. "
                            "실행하면서 녹화하려면 [③ ▶ 실행] 탭의 '방송도 녹화'를 쓰세요. 과장된 표정을 지을 때 [★ 표시]를 눌러 두면 나중에 찾기 쉬워요."))
        r = QHBoxLayout()
        self.btn_stream = QPushButton("● 방송 녹화 시작"); self.btn_stream.setMinimumHeight(36); self.btn_stream.clicked.connect(self.toggle_stream)
        self.btn_stream_mark = QPushButton("★ 표시"); self.btn_stream_mark.setEnabled(False)
        self.btn_stream_mark.clicked.connect(lambda: self.worker and self.worker.command("mark"))
        r.addWidget(self.btn_stream, 2); r.addWidget(self.btn_stream_mark, 1); side.addLayout(r)
        self.lbl_stream = QLabel(""); self.lbl_stream.setWordWrap(True); side.addWidget(self.lbl_stream)
        side.addStretch(1)
        self.stream_seg.add("● 방송 녹화", pb)
        self.stream_seg.add("후보 찾기", self._tab_mine())
        return self.stream_seg

    def rec_running(self):
        return bool(self.rec_page.worker and self.rec_page.worker.isRunning())

    def toggle_rec_page(self):
        if self.rec_running():
            self.rec_page.leave(); self._rec_ui(); self.refresh_all(); return
        if self.busy():
            return
        self.rec_shim.cfg = copy.deepcopy(self.cfg)
        self.rec_page.enter()
        self.rec_page.worker.failed.connect(lambda _m: QTimer.singleShot(0, self._rec_ui))
        self.rec_page.worker.finished.connect(self._rec_ui)
        self._rec_ui()

    def _rec_ui(self):
        on = self.rec_running()
        self.btn_rec_on.setText("입력 끄기" if on else "입력 켜기")
        if not on:
            self.rec_page.preview.clear_image("[입력 켜기]를 누르면 시작해요")
            QTimer.singleShot(0, self._flush_settings)

    def _rec_train(self):
        if self.rec_running():
            if self.rec_page.recording or self.rec_page.count_left:
                self.error("녹화가 끝난 뒤 눌러 주세요.", "알림"); return
            self.rec_page.leave(); self._rec_ui()
        self.train()

    def _tab_train(self):
        """② 학습: 결과는 표정마다 쉬운 판정으로, 숫자 표는 [자세히 보기] 안에"""
        w = QWidget(); v = QVBoxLayout(w)
        r = QHBoxLayout()
        self.btn_train = QPushButton("학습 시작"); self.btn_train.setMinimumHeight(34); self.btn_train.clicked.connect(self.train)
        self.btn_train.setProperty("primary", True)
        r.addWidget(self.btn_train); r.addWidget(note("녹화 데이터로 표정별 감지 모델을 만들어요. 녹화를 더 했다면 다시 학습하세요.")); r.addStretch(1)
        v.addLayout(r)
        self.lbl_train_head = QLabel(); f = self.lbl_train_head.font(); f.setPointSize(13); f.setBold(True)
        self.lbl_train_head.setFont(f); self.lbl_train_head.setWordWrap(True)
        self.lbl_train_sub = note(""); self.lbl_train_sub.setTextFormat(Qt.RichText)
        self.lbl_train_sub.linkActivated.connect(self._next_clicked)
        v.addWidget(self.lbl_train_head); v.addWidget(self.lbl_train_sub)
        # 표정별 결과
        self.train_list = QWidget(); self.train_rows = QVBoxLayout(self.train_list)
        self.train_rows.setContentsMargins(0, 4, 0, 4); self.train_rows.addStretch(1)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame); sc.setWidget(self.train_list)
        v.addWidget(sc, 1)
        self.btn_train_detail = QPushButton("숫자로 자세히 보기 ▸"); self.btn_train_detail.setCheckable(True)
        self.btn_train_detail.toggled.connect(self._train_detail)
        dr = QHBoxLayout(); dr.addWidget(self.btn_train_detail); dr.addStretch(1); v.addLayout(dr)
        self.train_detail = QWidget(); h = QHBoxLayout(self.train_detail); h.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.train_detail, 1)
        g1 = QGroupBox("녹화된 데이터"); l1 = QVBoxLayout(g1)
        self.tbl_counts = QTableWidget(0, 2); self.tbl_counts.setHorizontalHeaderLabels(["표정", "프레임 수"])
        self.tbl_counts.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.tbl_counts.verticalHeader().hide()
        l1.addWidget(self.tbl_counts); h.addWidget(g1, 1)
        g2 = QGroupBox("검증 결과 (학습에 안 쓴 구간으로 평가)"); l2 = QVBoxLayout(g2)
        self.tbl_eval = QTableWidget(0, 5)
        self.tbl_eval.setHorizontalHeaderLabels(["표정", "잡아냄", "말하며 잡아냄", "말할 때 잘못 켜짐", "다른 얼굴에 잘못 켜짐"])
        self.tbl_eval.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.tbl_eval.verticalHeader().hide()
        l2.addWidget(self.tbl_eval); l2.addWidget(note("잡아냄은 높을수록(90%↑), 잘못 켜짐은 낮을수록(5%↓) 좋아요. "
                                                      "낮게 나온 표정은 더 녹화하거나 더 구분되는 표정으로 바꿔 보세요."))
        h.addWidget(g2, 2)
        self.train_detail.setVisible(False)
        self.train_result = None
        return w

    def _train_detail(self, on):
        self.train_detail.setVisible(on)
        self.btn_train_detail.setText("숫자 숨기기 ◂" if on else "숫자로 자세히 보기 ▸")

    def _clear_train_rows(self):
        while self.train_rows.count() > 1:          # 마지막 stretch는 남겨요
            it = self.train_rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _render_train(self):
        """학습 화면 위쪽 문구와 표정별 결과. 이번 실행에서 학습한 결과가 없으면 지금 상태로 안내해요."""
        self._clear_train_rows()
        res = self.train_result
        if res is None:
            key, tone, text, btn = getattr(self, "data_step", None) or ("", "", "", "")
            mc, mt = getattr(self, "model_chip", ("faint", ""))
            if key in ("editor", "record"):
                self.lbl_train_head.setText("아직 학습할 수 없어요")
                theme.set_tone(self.lbl_train_head, "warn")
                self.lbl_train_sub.setText(f"{text} &nbsp;→&nbsp; <a href='{key}'>[{btn}]</a>")
            elif mc == "ok":
                self.lbl_train_head.setText(f"{mt}")
                theme.set_tone(self.lbl_train_head, "ok")
                self.lbl_train_sub.setText("결과를 다시 보려면 [학습 시작]을 누르세요. 녹화를 더 했다면 다시 학습하면 돼요.")
            else:
                self.lbl_train_head.setText("녹화는 다 됐어요. [학습 시작]을 눌러 주세요")
                theme.set_tone(self.lbl_train_head, "accent")
                self.lbl_train_sub.setText("보통 10~30초 걸려요. 끝나면 표정마다 결과가 여기에 나와요.")
            return
        rows = {r["label"]: r for r in res["rows"]}
        weak = []
        for lab in res["labels"]:
            j = judge_row(rows.get(lab))
            line = QWidget(); hl = QHBoxLayout(line); hl.setContentsMargins(4, 2, 4, 2)
            lb = QLabel(f"<span style='color:{theme.c(j['tone'])}; font-size:15px'><b>{j['icon']} {j['word']}</b></span>"
                        f" &nbsp;<b>{lab}</b> — {j['advice']}")
            lb.setTextFormat(Qt.RichText); lb.setWordWrap(True)
            hl.addWidget(lb, 1)
            if j["level"] in ("fair", "weak"):
                weak.append(lab)
                b = QPushButton("이 표정 더 녹화")
                b.clicked.connect(lambda _=False, n=lab: self.record_more(n))
                hl.addWidget(b)
            self.train_rows.insertWidget(self.train_rows.count() - 1, line)
        bad = [n for n in weak if judge_row(rows.get(n))["level"] == "weak"]
        if bad:
            self.lbl_train_head.setText(f"학습했어요. {len(bad)}개는 더 녹화해 주세요")
            theme.set_tone(self.lbl_train_head, "warn")
            self.lbl_train_sub.setText("[이 표정 더 녹화]로 보충한 뒤 다시 학습하면 좋아져요. 그대로 써 봐도 돼요.")
        elif weak:
            self.lbl_train_head.setText("학습했어요. 바로 써도 괜찮아요")
            theme.set_tone(self.lbl_train_head, "ok")
            self.lbl_train_sub.setText("‘괜찮아요’인 표정은 더 녹화하면 더 정확해져요. "
                                       "<a href='run'>[실행하러 가기]</a>")
        else:
            self.lbl_train_head.setText("학습 완료! 모든 표정이 잘 구분돼요")
            theme.set_tone(self.lbl_train_head, "ok")
            self.lbl_train_sub.setText("<a href='run'>[실행하러 가기]</a>")

    def record_more(self, label):
        """[이 표정 더 녹화]: 표정 녹화 화면으로 가서 입력을 켜고 그 표정을 골라 둬요."""
        self.tabs.setCurrentWidget(self.tab_rec)
        if self.tabs.currentWidget() is not self.tab_rec or not self.rec_seg.set_current(0):
            return
        if not self.rec_running():
            self.toggle_rec_page()
        steps = getattr(self.rec_page, "steps", None) or []
        i = next((k for k, st in enumerate(steps) if st[0] == label), None)
        if i is not None and self.rec_running():
            self.rec_page.lst.setCurrentRow(i)

    def _tab_mine(self):
        w = QWidget(); v = QVBoxLayout(w)
        v.addWidget(note("방송 녹화에서 이미 학습한 표정과 비슷한 장면, 그리고 반복된 새 표정 패턴을 찾아요. "
                         "검토 페이지(브라우저)에서 ✓/✗를 고르고 [결과 저장]으로 review.json을 받은 뒤, 아래 [검토 결과 반영]을 누르세요."))
        self.lst_sessions = QListWidget(); v.addWidget(self.lst_sessions, 1)
        self.lbl_mine_empty = note("방송 녹화가 아직 없어요. <a href='stream'>[● 방송 녹화]</a>에서 녹화하거나, "
                                   "실행할 때 ‘방송도 녹화’를 켜 두면 여기에 생겨요.", "warn")
        self.lbl_mine_empty.setTextFormat(Qt.RichText)
        self.lbl_mine_empty.linkActivated.connect(lambda _k: self.stream_seg.set_current(0))
        v.addWidget(self.lbl_mine_empty)
        r = QHBoxLayout()
        self.btn_mine = QPushButton("후보 찾기"); self.btn_mine.setMinimumHeight(34); self.btn_mine.clicked.connect(self.mine)
        self.btn_reopen = QPushButton("검토 페이지 다시 열기"); self.btn_reopen.setEnabled(False); self.btn_reopen.clicked.connect(self.reopen_review)
        self.btn_apply = QPushButton("검토 결과 반영 (review.json)"); self.btn_apply.clicked.connect(self.apply_review)
        self.btn_retrain = QPushButton("다시 학습"); self.btn_retrain.clicked.connect(self.train)
        self.btn_open_streams = QPushButton("녹화 폴더 열기"); self.btn_open_streams.clicked.connect(
            lambda: self._open_folder(core.STREAMS_DIR))
        for b in (self.btn_mine, self.btn_reopen, self.btn_apply, self.btn_retrain, self.btn_open_streams):
            r.addWidget(b)
        v.addLayout(r)
        return w

    SENS = [  # (켜지는 기준, 꺼지는 기준, 계속 넘어야 하는 시간(초), 최소 유지초, 설명)
        (0.88, 0.55, 0.33, 1.2, "아주 둔하게: 표정을 확실하게 지을 때만 켜져요. 오발동이 거의 없어요."),
        (0.82, 0.50, 0.27, 1.0, "둔하게: 오발동이 적은 편이에요. 가끔 표정을 놓칠 수 있어요."),
        (0.75, 0.45, 0.2, 0.8, "보통 (추천): 대부분 잘 맞아요."),
        (0.65, 0.40, 0.13, 0.6, "민감하게: 살짝만 지어도 켜져요. 가끔 다른 얼굴에도 켜질 수 있어요."),
        (0.55, 0.35, 0.1, 0.5, "아주 민감하게: 빨리 반응하지만 오발동이 늘어요."),
    ]

    def _tab_settings(self):
        from gui_common import KeyCaptureEdit
        w = QWidget(); h = QHBoxLayout(w)
        left = QVBoxLayout(); h.addLayout(left, 1)
        g = QGroupBox("얼굴 입력"); f = QFormLayout(g)
        self.cmb_source = QComboBox()
        for k, t in SOURCE_LABELS.items():
            if k != "webcam":      # 웹캠 직접 입력은 숨김 (이미 웹캠을 쓰는 설정이면 그때만 보여요)
                self.cmb_source.addItem(t + ("  (추천)" if k == "vts" else ""), k)
        self.spn_cam = QSpinBox(); self.spn_cam.setRange(0, 9)
        self.lbl_cam = QLabel("카메라 번호")
        f.addRow("어디서 받을까요", self.cmb_source); f.addRow(self.lbl_cam, self.spn_cam)
        f.addRow(note("입력 방식마다 녹화·학습이 따로예요. 바꾸면 그 방식으로 다시 녹화·학습해야 해요."))
        self.cmb_source.currentIndexChanged.connect(self._source_ui)
        left.addWidget(g)
        g = QGroupBox("표정이 켜지는 민감도"); gv = QVBoxLayout(g)
        self.sld_sens = QSlider(Qt.Horizontal); self.sld_sens.setRange(0, 4); self.sld_sens.setTickPosition(QSlider.TicksBelow)
        sr = QHBoxLayout(); sr.addWidget(QLabel("둔하게")); sr.addWidget(self.sld_sens, 1); sr.addWidget(QLabel("민감하게"))
        gv.addLayout(sr)
        self.lbl_sens = note(""); gv.addWidget(self.lbl_sens)
        self.sld_sens.valueChanged.connect(self._sens_changed)
        self.sld_sens.sliderReleased.connect(lambda: self._sens_changed(self.sld_sens.value()))  # 같은 칸에 놓아도 적용
        gv.addWidget(note("여기는 모든 표정의 공통값이에요. 표정마다 따로 정하려면 [① 표정·움직임] 탭에서 바꾸세요. "
                          "공통값과 같은 값을 쓰던 표정은 같이 바뀌어요."))
        left.addWidget(g)
        g = QGroupBox("VTS에서 직접 바꿀 때"); f = QFormLayout(g)
        self.chk_manual = QCheckBox("내가 VTS에서 표정을 직접 바꾸면 잠시 손 떼기")
        self.dsp_manual = QDoubleSpinBox(); self.dsp_manual.setRange(1, 300); self.dsp_manual.setSuffix(" 초"); self.dsp_manual.setDecimals(0)
        f.addRow(self.chk_manual); f.addRow("손 떼는 시간", self.dsp_manual)
        f.addRow(note("VTS 버튼이나 다른 플러그인으로 표정을 바꾸면, 이 시간 동안 같은 종류의 표정은 자동으로 켜지 않아요. "
                      "직접 켠 표정이 켜져 있는 동안은 계속 기다려요."))
        left.addWidget(g)
        g = QGroupBox("화면"); f = QFormLayout(g)
        self.cmb_theme = QComboBox()
        for k, t in theme.MODES.items():
            self.cmb_theme.addItem(t, k)
        self.cmb_theme.currentIndexChanged.connect(self._theme_picked)
        f.addRow("화면 테마", self.cmb_theme)
        f.addRow(note("고르면 바로 바뀌고 저장돼요. 어두운 방송 화면에 맞추려면 [어둡게]를 골라 보세요."))
        self.chk_mini = QCheckBox("실행할 때 작은 창 띄우기 (항상 위)")
        self.chk_tray = QCheckBox("알림 영역(트레이)에 아이콘 두기")
        for c in (self.chk_mini, self.chk_tray):
            c.toggled.connect(self._extras_apply); c.toggled.connect(self._settings_changed)
            f.addRow(c)
        f.addRow(note("둘 다 처음에는 꺼져 있어요. OBS에서 '디스플레이 캡처'를 쓰면 작은 창이 방송에 나올 수 있어요 "
                      "('창 캡처'나 VTS '게임 캡처'는 괜찮아요). 트레이를 켜도 창을 닫으면 프로그램이 끝나요."))
        left.addWidget(g)
        left.addStretch(1)

        mid = QVBoxLayout(); h.addLayout(mid, 1)
        g = QGroupBox("단축키  (이 창이 뒤에 있어도 동작)"); f = QFormLayout(g)
        self.chk_hk = QCheckBox("단축키 사용"); f.addRow(self.chk_hk)
        self.txt_hk = {}
        for a, t in ACTION_LABELS.items():
            e = KeyCaptureEdit()
            clr = QPushButton("지우기"); clr.clicked.connect(lambda _=False, ed=e: (ed.set_combo(""), self._settings_changed()))
            e.changed.connect(self._settings_changed)
            row = QHBoxLayout(); row.addWidget(e, 1); row.addWidget(clr)
            self.txt_hk[a] = e; f.addRow(t, row)
        f.addRow(note("칸을 클릭하고 원하는 키 조합을 누르면 등록돼요. <b>VTS 핫키와 같은 조합은 피하세요</b>. "
                      "동시에 눌리면 로그에 경고가 떠요. Stream Deck에서 보낸 키도 받아요."))
        mid.addWidget(g)
        g = QGroupBox("OBS 화면  (선택)"); f = QFormLayout(g)
        self.chk_obs = QCheckBox("녹화 미리보기·방송 녹화 썸네일을 OBS 화면으로"); f.addRow(self.chk_obs)
        self.txt_obs_host = QLineEdit(); self.spn_obs_port = QSpinBox(); self.spn_obs_port.setRange(1, 65535)
        hp = QHBoxLayout(); hp.addWidget(self.txt_obs_host, 2); hp.addWidget(QLabel("포트")); hp.addWidget(self.spn_obs_port, 1)
        f.addRow("OBS 주소", hp)
        self.txt_obs_pw = QLineEdit(); self.txt_obs_pw.setEchoMode(QLineEdit.Password)
        self.txt_obs_pw.setPlaceholderText("OBS WebSocket 비밀번호 (없으면 비워 두기)")
        f.addRow("비밀번호", self.txt_obs_pw)
        self.cmb_obs_src = QComboBox(); self.cmb_obs_src.setEditable(True)
        self.cmb_obs_src.lineEdit().setPlaceholderText("예: 카메라, 웹캠, VTube Studio")
        self.btn_obs_check = QPushButton("OBS 소스 목록 불러오기 · 연결 확인"); self.btn_obs_check.clicked.connect(self.check_obs)
        f.addRow("받을 소스", self.cmb_obs_src); f.addRow(self.btn_obs_check)
        self.chk_obs_run = QCheckBox("그냥 실행할 때도 받기  (보통은 꺼 두세요)"); f.addRow(self.chk_obs_run)
        f.addRow(note("카메라는 OBS가 쓰고 있어서, 이 도구는 OBS에게 화면 사진만 작게·가끔(초당 2장) 받아요. "
                      "표정 학습에는 쓰지 않아요. OBS 메뉴 <b>[도구 → WebSocket 서버 설정]</b>에서 서버를 켜고 "
                      "<b>[연결 정보 표시]</b>의 비밀번호를 넣어 주세요.<br>"
                      "<b>얼굴이 나오는 카메라 소스를 고르면 방송 녹화 썸네일에 실제 얼굴 사진이 저장돼요</b> "
                      "(이 PC의 data 폴더에만, 밖으로 보내지 않아요). 얼굴 대신 아바타를 보려면 VTube Studio 소스를 고르세요."))
        mid.addWidget(g)
        r = QHBoxLayout()
        self.lbl_settings_state = note("바꾸면 바로 저장돼요.")
        self.lbl_settings_state.setTextFormat(Qt.RichText)
        bo = QPushButton("데이터 폴더 열기"); bo.clicked.connect(lambda: self._open_folder(core.DATA_ROOT))
        r.addWidget(self.lbl_settings_state, 1); r.addWidget(bo)
        mid.addLayout(r)
        self.btn_adv = QPushButton("고급 설정 보기 ▸"); self.btn_adv.setCheckable(True); self.btn_adv.toggled.connect(self._adv_toggle)
        mid.addWidget(self.btn_adv)
        mid.addStretch(1)

        self.adv = QWidget(); right = QVBoxLayout(self.adv); right.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.adv, 1)
        g = QGroupBox("고급: VTube Studio 연결"); f = QFormLayout(g)
        self.txt_host = QLineEdit(); self.spn_port = QSpinBox(); self.spn_port.setRange(1, 65535)
        self.spn_vfps = QSpinBox(); self.spn_vfps.setRange(5, 50)
        f.addRow("주소", self.txt_host); f.addRow("포트", self.spn_port); f.addRow("VTS 입력 받는 횟수/초", self.spn_vfps)
        b = QPushButton("VTS 핫키·표정·입력값 목록 보기"); b.clicked.connect(self.show_vts_list); f.addRow(b)
        right.addWidget(g)
        g = QGroupBox("고급: 감지 숫자  (민감도 슬라이더가 이 값을 바꿔요)"); f = QFormLayout(g)
        self.dsp_on = QDoubleSpinBox(); self.dsp_off = QDoubleSpinBox(); self.dsp_smooth = QDoubleSpinBox(); self.dsp_min = QDoubleSpinBox()
        for d in (self.dsp_on, self.dsp_off):
            d.setRange(0.05, 1.0); d.setSingleStep(0.05)
        self.dsp_smooth.setRange(0, 1.0); self.dsp_smooth.setSingleStep(0.01); self.dsp_smooth.setDecimals(3)
        self.dsp_min.setRange(0, 10); self.dsp_min.setSingleStep(0.1)
        self.dsp_hold = QDoubleSpinBox(); self.dsp_hold.setRange(0.0, 3.0); self.dsp_hold.setSingleStep(0.05)
        self.dsp_cool = QDoubleSpinBox(); self.dsp_cool.setRange(0, 120); self.dsp_cool.setSingleStep(0.5)
        f.addRow("켜지는 기준", self.dsp_on); f.addRow("꺼지는 기준", self.dsp_off)
        f.addRow("계속 넘어야 켜지고 꺼짐(초)", self.dsp_hold)
        f.addRow("최소 유지(초)", self.dsp_min); f.addRow("꺼진 뒤 다시 켜기까지 쉼(초)", self.dsp_cool)
        f.addRow("값 부드럽게(초, 0=없음)", self.dsp_smooth)
        for d in (self.dsp_on, self.dsp_off, self.dsp_hold, self.dsp_min):
            d.valueChanged.connect(self._sens_from_numbers)
        right.addWidget(g)
        g = QGroupBox("고급: config.json 직접 편집"); gl = QVBoxLayout(g)
        self.txt_json = QPlainTextEdit(); mono = QFont("Consolas" if sys.platform == "win32" else "monospace")
        mono.setStyleHint(QFont.Monospace); self.txt_json.setFont(mono)
        gl.addWidget(self.txt_json, 1)
        bj = QPushButton("검사 후 저장"); bj.clicked.connect(self.save_json); gl.addWidget(bj)
        right.addWidget(g, 1)
        self.adv.setVisible(False)
        # 바꾸면 잠깐 뒤에 저장해요 (글자를 치는 동안 여러 번 저장하지 않게)
        self._settings_loading = False
        self._settings_pending = False
        self._save_timer = QTimer(self); self._save_timer.setSingleShot(True); self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self.save_settings)
        for sig in (self.cmb_source.currentIndexChanged, self.spn_cam.valueChanged, self.spn_vfps.valueChanged,
                    self.txt_host.textChanged, self.spn_port.valueChanged,
                    self.dsp_on.valueChanged, self.dsp_off.valueChanged, self.dsp_hold.valueChanged, self.dsp_cool.valueChanged,
                    self.dsp_min.valueChanged, self.dsp_smooth.valueChanged, self.chk_manual.toggled,
                    self.dsp_manual.valueChanged, self.chk_hk.toggled,
                    self.chk_obs.toggled, self.chk_obs_run.toggled, self.txt_obs_host.textChanged,
                    self.spn_obs_port.valueChanged, self.txt_obs_pw.textChanged, self.cmb_obs_src.editTextChanged):
            sig.connect(self._settings_changed)
        return w

    def _settings_changed(self, *_):
        if self._settings_loading or self.cfg is None:
            return
        self.lbl_settings_state.setText(theme.span("저장하는 중…", "faint"))
        self._save_timer.start()

    def _settings_blocked(self):
        """실행·녹화·학습 중에는 설정을 바로 바꾸지 않아요 (입력 방식이 바뀌면 데이터 폴더가 바뀌어요)."""
        return bool((self.worker and self.worker.isRunning()) or self.rec_running()
                    or (self.task and self.task.isRunning()))

    def _flush_settings(self):
        """멈춘 뒤 기다리던 설정 저장"""
        if self._settings_pending and not self._settings_blocked():
            self.save_settings()

    def _theme_picked(self, _i=None):
        """화면 테마는 [저장] 없이 바로 적용하고 저장해요 (다른 설정은 건드리지 않아요)."""
        mode = self.cmb_theme.currentData()
        theme.apply(mode)
        if not self.cfg or self.cfg.get("ui", {}).get("theme") == mode:
            return
        self.cfg.setdefault("ui", {})["theme"] = mode
        try:
            c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
            c.setdefault("ui", {})["theme"] = mode
            core.save_config(c)
        except (OSError, ValueError) as e:
            core.log(f"[경고] 화면 테마를 저장하지 못했어요: {e}")
            return
        self.txt_json.setPlainText(core.CONFIG_PATH.read_text(encoding="utf-8"))

    def _theme_changed(self):
        """테마가 바뀌면 서식 문구(색이 글자 안에 들어간 것)를 다시 만들어요."""
        if self.cfg:
            self._render_chips()
            self._render_train()

    def _triggers_picked(self, on):
        """[표정 켜고 끄기]: 실행 중이면 바로 바꾸고, 다음 실행을 위해 저장해요 (다른 설정은 건드리지 않아요)."""
        if self.worker and self.worker.kind == "live":
            self.worker.command("toggle_triggers")
        if not self.cfg or bool(self.cfg.get("triggers_enabled", True)) == on:
            return
        self.cfg["triggers_enabled"] = on
        try:
            c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
            c["triggers_enabled"] = on
            core.save_config(c)
        except (OSError, ValueError) as e:
            core.log(f"[경고] 표정 켜고 끄기 설정을 저장하지 못했어요: {e}")
            return
        self.txt_json.setPlainText(core.CONFIG_PATH.read_text(encoding="utf-8"))

    # ------------------------------------------------------- 작은 창 · 트레이
    def _extras_apply(self, *_):
        """설정의 [작은 창]·[트레이] 체크에 맞춰 만들거나 치워요 (둘 다 기본 꺼짐)."""
        import gui_mini
        running = bool(self.worker and self.worker.kind == "live")
        if self.chk_mini.isChecked() and not self.mini:
            self.mini = gui_mini.MiniWindow(self)
            self.mini.set_state(*self._run_state)
            if running:
                self.mini.show()
        elif not self.chk_mini.isChecked() and self.mini:
            self.mini.close(); self.mini.deleteLater(); self.mini = None
        if self.chk_tray.isChecked() and not self.tray:
            if not gui_mini.tray_available():
                core.log("[경고] 이 컴퓨터에서는 알림 영역(트레이) 아이콘을 쓸 수 없어요.")
                return
            self.tray = gui_mini.Tray(self)
            self.tray.set_state(*self._run_state)
            self.tray.show()
        elif not self.chk_tray.isChecked() and self.tray:
            self.tray.hide(); self.tray.deleteLater(); self.tray = None

    def _extras_state(self, text, tone, sub, running):
        """실행 상태를 작은 창·트레이에도 보여요."""
        self._run_state = (text, tone, sub, running)
        for x in (self.mini, self.tray):
            if x:
                x.set_state(*self._run_state)

    def show_main(self):
        """작은 창·트레이에서 큰 창 열기"""
        if self.isMinimized():
            self.showNormal()
        self.show(); self.raise_(); self.activateWindow()
        self.tabs.setCurrentWidget(self.tab_run)

    def _adv_toggle(self, on):
        self.adv.setVisible(on)
        self.btn_adv.setText("고급 설정 숨기기 ◂" if on else "고급 설정 보기 ▸")

    def _source_ui(self):
        cam = self.cmb_source.currentData() == "webcam"
        self.lbl_cam.setVisible(cam); self.spn_cam.setVisible(cam)

    def _sens_changed(self, i):
        if getattr(self, "_sens_sync", False):
            return
        on, off, hold, mn, desc = self.SENS[i]
        self._sens_sync = True
        self.dsp_on.setValue(on); self.dsp_off.setValue(off); self.dsp_hold.setValue(hold); self.dsp_min.setValue(mn)
        self._sens_sync = False
        self.lbl_sens.setText(desc)

    def _sens_from_numbers(self, *_):
        if getattr(self, "_sens_sync", False):
            return
        cur = (round(self.dsp_on.value(), 2), round(self.dsp_off.value(), 2), round(self.dsp_hold.value(), 2), round(self.dsp_min.value(), 2))
        match = next((i for i, p in enumerate(self.SENS) if (p[0], p[1], p[2], p[3]) == cur), None)
        self._sens_sync = True
        if match is not None:
            self.sld_sens.setValue(match); self.lbl_sens.setText(self.SENS[match][4])
        else:
            near = min(range(5), key=lambda i: abs(self.SENS[i][0] - cur[0]))
            self.sld_sens.setValue(near)
            self.lbl_sens.setText("직접 조정한 값을 쓰고 있어요 (고급 설정에서 확인). 슬라이더를 움직이면 그 단계 값으로 바뀌어요.")
        self._sens_sync = False

    # ---------------------------------------------------------------- 공통
    def _append_log(self, s):
        box = getattr(self, "logbox", None)
        if box is None:  # 로그 창이 생기기 전에 온 로그는 모아 뒀다가 창이 생기면 보여 줘요
            self.__dict__.setdefault("_early_log", []).append(s)
            return
        box.appendPlainText(s)
        last = s.strip().splitlines()[-1] if s.strip() else ""
        self.lbl_last_log.setText(last)
        self.lbl_last_log.setToolTip(last)
        if last.startswith("[오류]"):
            self.show_log(True)

    def show_log(self, on):
        """아래 로그 창 펼치기/접기. 평소에는 마지막 한 줄만 보여 줘요."""
        on = bool(on)
        self.logbox.setVisible(on)
        self.lbl_last_log.setVisible(not on)
        self.btn_log.blockSignals(True); self.btn_log.setChecked(on); self.btn_log.blockSignals(False)
        self.btn_log.setText("로그 접기 ▾" if on else "로그 보기 ▴")
        if on:
            self.logbox.verticalScrollBar().setValue(self.logbox.verticalScrollBar().maximum())

    def error(self, msg, title="오류"):
        if title == "알림":
            QMessageBox.information(self, title, msg); return
        self.show_log(True)
        head, todo, detail = friendly_error(msg)
        core.log(f"[오류] {head}" + (f"  ({msg.splitlines()[0]})" if detail else ""))
        box = QMessageBox(QMessageBox.Warning, head, head, parent=self)
        if todo:
            box.setInformativeText(todo)
        if detail:
            box.setDetailedText(detail)
        copy_btn = box.addButton("문제 보고용 정보 복사", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() is copy_btn:
            self.copy_diagnostics()

    def _open_folder(self, p):
        Path(p).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def busy(self):
        if self.rec_running():
            self.error("[녹화] 탭에서 입력이 켜져 있어요. 먼저 [입력 끄기]를 눌러 주세요.", "알림")
            return True
        if self.worker and self.worker.isRunning():
            self.error("다른 작업(실행/녹화)이 켜져 있어요. 먼저 멈춰 주세요.", "알림")
            return True
        if self.task and self.task.isRunning():
            self.error("학습/후보 찾기가 진행 중이에요. 끝날 때까지 기다려 주세요.", "알림")
            return True
        return False

    def reload_config(self, keep_editor=False):
        try:
            self.cfg = core.load_config()
        except AppError as e:
            self.error(str(e)); return
        c = self.cfg
        self._settings_loading = True
        if c["input"]["source"] == "webcam" and self.cmb_source.findData("webcam") < 0:
            self.cmb_source.addItem(SOURCE_LABELS["webcam"] + "  (고급)", "webcam")
        self.cmb_source.setCurrentIndex(max(0, self.cmb_source.findData(c["input"]["source"])))
        self.spn_cam.setValue(int(c.get("camera", 0))); self.spn_vfps.setValue(int(c["input"]["vts_fps"]))
        self.txt_host.setText(c["vts"]["host"]); self.spn_port.setValue(int(c["vts"]["port"]))
        d = c["detection"]
        self.chk_triggers.blockSignals(True)
        self.chk_triggers.setChecked(bool(c.get("triggers_enabled", True)))
        self.chk_triggers.blockSignals(False)
        self.dsp_on.setValue(d["on_threshold"]); self.dsp_off.setValue(d["off_threshold"]); self.dsp_hold.setValue(d["hold_sec"])
        self.dsp_min.setValue(d["min_active_sec"]); self.dsp_smooth.setValue(d["smoothing_sec"]); self.dsp_cool.setValue(d["cooldown_sec"])
        self.chk_manual.setChecked(bool(c["manual"]["enabled"])); self.dsp_manual.setValue(float(c["manual"]["hold_sec"]))
        self.chk_hk.setChecked(bool(c["hotkeys"].get("enabled", True)))
        mode = c.get("ui", {}).get("theme", "system")
        self.cmb_theme.blockSignals(True)
        self.cmb_theme.setCurrentIndex(max(0, self.cmb_theme.findData(mode)))
        self.cmb_theme.blockSignals(False)
        theme.apply(mode)
        self.chk_mini.setChecked(bool(c["ui"].get("mini_window", False)))
        self.chk_tray.setChecked(bool(c["ui"].get("tray", False)))
        for a, e in self.txt_hk.items():
            e.set_combo(c["hotkeys"].get(a, ""))
        o = c["obs"]
        self.chk_obs.setChecked(bool(o.get("enabled"))); self.chk_obs_run.setChecked(bool(o.get("use_in_run")))
        self.txt_obs_host.setText(o.get("host") or "localhost"); self.spn_obs_port.setValue(int(o.get("port") or 4455))
        self.txt_obs_pw.setText(core.load_password())
        self.cmb_obs_src.setEditText(o.get("source") or "")
        self._sens_from_numbers()
        self._source_ui()
        self._settings_loading = False
        self._extras_apply()
        self.rec_shim.cfg = copy.deepcopy(c)
        self.txt_json.setPlainText(core.CONFIG_PATH.read_text(encoding="utf-8"))
        if not keep_editor and not self.editor.dirty:
            self.editor.load(self.cfg)
        self.refresh_all()

    def refresh_all(self):
        c = self.cfg
        self.model_chip = self._model_status()
        self.data_step = self._data_step()
        self._render_chips()
        if self.model_chip[0] != "ok":      # 녹화·표정이 바뀌었으면 지난 결과는 안 맞아요
            self.train_result = None
        self._render_train()
        hk = c["hotkeys"]
        if hk.get("enabled", True):
            self.lbl_hotkeys.setText("단축키: " + "   ".join(f"{ACTION_LABELS[a]} {pretty_combo(hk.get(a))}" for a in ACTION_LABELS if hk.get(a)))
        else:
            self.lbl_hotkeys.setText("단축키 꺼짐 (설정에서 켤 수 있어요)")
        counts = core.sample_counts()
        # 학습 탭 데이터 표
        self.tbl_counts.setRowCount(0)
        for name, n in sorted(counts.items()):
            r = self.tbl_counts.rowCount(); self.tbl_counts.insertRow(r)
            self.tbl_counts.setItem(r, 0, QTableWidgetItem(name)); self.tbl_counts.setItem(r, 1, QTableWidgetItem(str(n)))
        # 방송 목록
        self.lst_sessions.clear()
        for name, mins, marks in core.list_sessions():
            it = QListWidgetItem(f"{name}    {mins}분    표시 {marks}회")
            it.setData(Qt.UserRole, name); it.setFlags(it.flags() | Qt.ItemIsUserCheckable); it.setCheckState(Qt.Checked)
            self.lst_sessions.addItem(it)
        empty = not self.lst_sessions.count()
        if empty:
            it = QListWidgetItem("(방송 녹화가 아직 없어요)"); it.setFlags(Qt.NoItemFlags); self.lst_sessions.addItem(it)
        self.lbl_mine_empty.setVisible(empty)
        if not (self.task and self.task.isRunning()):
            self.btn_mine.setEnabled(not empty)

    # ---------------------------------------------------------------- 상태 표시
    NEED_FRAMES = 150   # 이만큼은 녹화돼야 학습할 만해요 (약 5초, 표정·움직임 탭 기준과 같아요)
    STEP_TABS = {"editor": "editor", "record": "tab_rec", "train": "tab_rec", "run": "tab_run"}
    RERECORD = {"old": "이제 VBridger의 웃음·눈·고개 값도 배워요. 표정을 다시 녹화해 주세요.",      # core.rerecord_reason()
                "changed": "VBridger 설정이 바뀌었어요. 표정을 다시 녹화해 주세요."}

    def _data_step(self):
        """녹화·학습 상태로 본 다음에 할 일: (할 일, 색 이름, 설명, 버튼 글자)"""
        det = core.detected_labels(self.cfg)
        if not det and not self.cfg.get("motions"):
            return ("editor", "warn", "자동으로 켤 표정이 아직 없어요.", "표정 정하러 가기")
        counts = core.sample_counts()
        why = core.rerecord_reason()                    # 예전 VBridger 녹화를 따로 둔 까닭
        if why:
            return ("record", "warn", self.RERECORD[why], "녹화하러 가기")
        short = [n for n in ["neutral", "talking"] + det if counts.get(n, 0) < self.NEED_FRAMES]
        if short:
            shown = ["평소 얼굴" if n == "neutral" else "말하기" if n == "talking" else n for n in short]
            return ("record", "warn", f"녹화가 부족해요: {short_list(shown)}", "녹화하러 가기")
        mc, mt = self.model_chip
        if mc != "ok":
            return ("train", "warn", "녹화는 다 됐어요. 학습이 필요해요." if mc == "bad" else f"{mt}.", "학습하기")
        return ("run", "ok", "준비됐어요! 방송할 때 [▶ 시작]을 누르고 켜 두세요.", "")

    def _render_next(self):
        step = getattr(self, "data_step", None)
        if step is None:
            return
        live = self._is_live()
        dry = self.chk_dry.isChecked()
        st = self.vts_state
        vts_off = st is not None and not st.get("ok") and core.SOURCE != "webcam"
        if live and dry:
            step = ("live", "accent", "연습 중이에요. VTS 표정은 아직 안 바뀌어요.", "실제로 실행하기")
        elif live:
            step = ("live", "ok", "▶ 실행 중이에요. 방송하는 동안 이 프로그램을 켜 두세요.", "")
        elif vts_off and step[0] != "train":     # 학습만 VTS 없이 할 수 있어요
            step = ("vts", "bad", "VTube Studio에 연결할 수 없어요. VTS를 켜고 ‘Start API’를 켜 주세요.", "방법 보기")
        elif step[0] == "run" and dry:
            step = ("run", "ok", "‘연습’이 켜져 있어요. 방송할 때는 실제로 실행해 주세요.", "실제로 실행하기")
        key, tone, text, btn = step
        self.next_step = key
        href = "real" if key in ("live", "run") else key
        # 실행 탭: 아직 준비가 안 됐으면 무엇부터 하면 되는지 (학습한 모델이 있으면 시작은 할 수 있어요)
        if key in ("live", "run"):
            self.lbl_run_hint.setText("")
        else:
            lead = "아직 실행할 준비가 안 됐어요: "
            if text == self.RERECORD["old"] and self.model_chip[0] != "bad" and self._model_cache[1]:
                lead = "예전에 학습한 대로 실행할 수 있어요. "       # 녹화만 따로 뒀고 모델은 그대로 있어요
            self.lbl_run_hint.setText(lead + text
                                      + (f" &nbsp;→&nbsp; <a href='{key}'>[{btn}]</a>" if btn else ""))
        self.lbl_run_hint.setVisible(key not in ("live", "run"))
        link = (f" &nbsp;→&nbsp; <a href='{href}' style='color:{theme.c('accent')}; font-weight:bold'>[{btn}]</a>" if btn else "")
        self.lbl_next.setText(theme.span("지금:" if live else "다음 할 일:", "faint") + " " + theme.span(text, tone, bold=True) + link)
        self._render_run_btn(live, dry)
        self._render_guide(live, dry)

    def _is_live(self):
        return bool(self.worker and self.worker.isRunning() and self.worker.kind == "live")

    def _render_run_btn(self, live, dry):
        """위쪽 [▶ 시작] / [■ 정지]: 어느 탭에서든 같은 자리에 있어요. 학습한 모델이 없으면 누를 수 없어요."""
        ready = live or (self.model_chip[0] != "bad" and bool(self._model_cache[1]))
        self.btn_run.setText("■ 정지" if live else ("▶ 연습 시작" if dry else "▶ 시작"))
        self.btn_run.setEnabled(ready)
        self.btn_run.setToolTip("" if ready else "학습까지 끝나면 누를 수 있어요.")
        # 강조 버튼은 한 화면에 하나만: 연습을 마쳤으면 [실제로 실행하기], 학습할 차례면 [학습 시작]
        theme.set_flag(self.btn_run, "primary", self.next_step == "run" and not (dry and self.practice))
        theme.set_flag(self.btn_train, "primary", self.data_step[0] == "train")

    def _render_guide(self, live, dry):
        """실행 탭의 안내 카드. 연습이면 [실제로 실행하기]로 이어 주고, 실행 중이면 방송 중에 어떻게 두면 되는지 알려요."""
        p = self.practice if dry else None
        if p and not live and not p["ran"]:      # 연결을 못 해서 시작도 못 했으면 이어 줄 게 없어요
            p = None
        self.guide.setVisible(bool(live or p))
        self.btn_real.setVisible(bool(p))
        if p:
            seen, rest = p["seen"], [n for n in p["all"] if n not in p["seen"]]
            if seen:
                head, tone = "잘 인식돼요! 이제 실제로 켜 볼까요?", "ok"
                sub = f"✓ 켜진 표정: {short_list(seen)}"
                if rest:
                    sub += f"\n○ 아직 안 켜진 표정: {short_list(rest)}" + (" (지어 보세요)" if live else "")
            elif not live:
                head, tone = "연습을 멈췄어요", ""
                sub = "VTS 표정까지 바뀌게 하려면 [실제로 실행하기]를 누르세요."
            elif p["all"] or not p["ran"]:
                head, tone = "지금은 연습이에요", "accent"
                sub = "표정을 지어서 막대가 빨간 선을 넘는지 보세요. VTS 표정은 아직 안 바뀌어요."
            else:
                head, tone = "지금은 연습이에요", "accent"
                sub = "꼬리·귀 막대가 잘 움직이면 [실제로 실행하기]를 누르세요."
            theme.set_flag(self.btn_real, "primary", bool(seen) or not live)
        elif live:
            head, tone = "방송하는 동안 이 프로그램을 켜 두세요", "ok"
            sub = "창은 최소화해도 돼요. 방송이 끝나면 [■ 정지]를 누르거나 이 창을 닫으세요."
        else:
            return
        self.lbl_guide.setText(head); theme.set_tone(self.lbl_guide, tone)
        self.lbl_guide_sub.setText(sub)

    def _next_clicked(self, key):
        if key == "editor":
            self.tabs.setCurrentWidget(self.editor)
        elif key == "record":
            self.tabs.setCurrentWidget(self.tab_rec)
            if self.tabs.currentWidget() is self.tab_rec:
                self.rec_seg.set_current(0)
        elif key == "train":
            self.train()
        elif key == "run":
            self.tabs.setCurrentWidget(self.tab_run)
        elif key == "real":
            self.tabs.setCurrentWidget(self.tab_run)
            if self.tabs.currentWidget() is self.tab_run:
                self.run_real()
        elif key == "vts":
            self._chip_clicked("vts")

    def start_tab(self):
        """프로그램을 켰을 때 열 탭: 준비됐으면 실행, 아니면 다음에 할 일이 있는 탭"""
        key = (getattr(self, "data_step", None) or ("editor",))[0]
        w = getattr(self, self.STEP_TABS.get(key, "editor"))
        self.tabs.blockSignals(True); self.tabs.setCurrentWidget(w); self.tabs.blockSignals(False)
        self._prev_tab = self.tabs.currentIndex()
        if key == "train":
            self.rec_seg.set_current(1)

    def _model_status(self):
        """(색 이름, 문구) 학습 상태"""
        if not core.MODEL_PATH.exists():
            return "bad", "학습 안 됨"
        st = core.MODEL_PATH.stat()
        key = (str(core.MODEL_PATH), st.st_mtime_ns, st.st_size)
        if getattr(self, "_model_cache", (None,))[0] != key:  # 모델 파일이 바뀌었을 때만 다시 읽어요 (탭 바꿀 때 멈춤 방지)
            try:
                m = core.load_model()
                self._model_cache = (key, set(m["detectors"].labels), list(m["features"]))
            except AppError:
                self._model_cache = (key, None, None)
        _, labels, features = self._model_cache
        if labels is None:
            return "warn", "다시 학습 필요 (이전 버전 모델)"
        counts = core.sample_counts()
        want = {l for l in core.detected_labels(self.cfg) if counts.get(l, 0) > 0}
        newer = core.DATA_PATH.exists() and core.DATA_PATH.stat().st_mtime > core.MODEL_PATH.stat().st_mtime + 1
        other = counts and core.samples_header_names() != features     # 다른 VBridger 설정의 녹화로 바뀜 (날짜로는 몰라요)
        if want != labels or newer or other:
            return "warn", "다시 학습 필요 (녹화·표정이 바뀌었어요)"
        return "ok", f"학습됨 · 표정 {len(labels)}개"

    def _render_chips(self):
        st = self.vts_state
        if st is None:
            vc, vt = "faint", "VTS 확인 중…"
        elif st.get("ok"):
            vc, vt = "ok", f"VTS 연결됨{' · ' + st['version'] if st.get('version') else ''}"
        else:
            vc, vt = "bad", "VTS 꺼짐"
        mc, mt = getattr(self, "model_chip", ("faint", ""))
        src = SOURCE_LABELS.get(core.SOURCE, core.SOURCE)
        chip = lambda c, t, href: (f"<a href='{href}' style='color:{theme.c('strong')}; text-decoration:none'>"
                                  f"<span style='color:{theme.c(c)}; font-size:14px'>●</span> {t}</a>")
        self.lbl_info.setText("&nbsp;&nbsp;&nbsp;".join([chip(vc, vt, "vts"), chip(mc, mt, "model"),
                                                          theme.span(f"입력: {src}", "faint")]))
        self.lbl_info.setToolTip(f"데이터 위치: {core.SRC_DIR}\n클릭하면 자세한 안내를 볼 수 있어요.")
        self._render_next()

    def _on_vts_status(self, st):
        changed = (self.vts_state or {}).get("ok") != st.get("ok")
        self.vts_state = st
        self._render_chips()
        if changed and self.vts_state is not None:
            core.log("[상태] VTube Studio " + ("연결됨" if st.get("ok") else "연결 안 됨"))

    def _chip_clicked(self, which):
        if which == "model":
            self.show_train()
        elif which == "vts":
            if (self.vts_state or {}).get("ok"):
                QMessageBox.information(self, "VTube Studio", f"VTS에 연결할 수 있어요. (VTS {self.vts_state.get('version', '')})")
            else:
                QMessageBox.information(self, "VTube Studio에 연결할 수 없어요",
                                        "1. VTube Studio를 켜 주세요.\n2. VTS 설정(톱니바퀴) 맨 아래의 ‘Start API (allow plugins)’를 켜 주세요.\n"
                                        f"3. 포트 번호가 VTS와 같은지 확인해 주세요 (지금: {self.cfg['vts']['port']}).")

    def copy_diagnostics(self):
        text = core.diagnostics(self.cfg, self.vts_state)
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, "복사했어요",
                                "문제 보고용 정보를 복사했어요. 메신저나 설문에 그대로 붙여 넣어 보내 주세요.\n\n"
                                "버전·설정·최근 로그만 들어 있고, 얼굴 녹화 데이터나 화면은 들어 있지 않아요.")

    def _open_readme(self):
        for p in (core.APP_DIR / "README.md", core.RES_DIR / "README.md"):
            if p.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))); return
        self.error("README.md 파일을 찾지 못했어요.", "알림")

    def _tab_changed(self, i):
        prev, self._prev_tab = self._prev_tab, i
        if self.tabs.widget(prev) is self.tab_rec and self.rec_running():
            if self.rec_page.recording or self.rec_page.count_left:
                self.tabs.blockSignals(True); self.tabs.setCurrentIndex(prev); self.tabs.blockSignals(False)
                self._prev_tab = prev
                self.error("녹화 중이에요. 녹화가 끝난 뒤 다른 탭으로 가 주세요.", "알림")
                return
            self.rec_page.leave(); self._rec_ui()
        if self.tabs.widget(prev) is self.editor and self.editor.dirty:
            ans = QMessageBox.question(self, "표정·움직임", "저장하지 않은 변경이 있어요. 저장할까요?",
                                       QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if ans == QMessageBox.Save:
                if not self.editor.save():
                    self.tabs.blockSignals(True); self.tabs.setCurrentIndex(prev); self.tabs.blockSignals(False)
                    self._prev_tab = prev
                    return
            elif ans == QMessageBox.Discard:
                self.editor.load(self.cfg)
            else:
                self.tabs.blockSignals(True); self.tabs.setCurrentIndex(prev); self.tabs.blockSignals(False)
                self._prev_tab = prev
                return
        if self.tabs.widget(i) is not None and not (self.worker and self.worker.isRunning()):
            self.refresh_all()
        if self.tabs.widget(i) is self.editor and self.vts_info is None and not (self.task and self.task.isRunning()):
            self._auto_vts()

    def _auto_vts(self):
        """표정·움직임 탭을 처음 열면 VTS 목록을 조용히 불러와요 (실패해도 알림창 없이)."""
        cfg = copy.deepcopy(self.cfg)
        self.editor.vts_state.setText("VTS에서 표정 목록을 불러오는 중…")
        t = TaskWorker(lambda: core.check_vts(cfg))

        def ok(info):
            self.vts_info = info
            self.editor.set_vts_info(info)

        def fail(_msg):
            self.editor.vts_state.setText("VTS에 연결하지 못해서 표정 목록을 불러오지 못했어요. VTS를 켜고 "
                                          "<b>[VTS에서 표정 목록 불러오기]</b>를 눌러 주세요. (목록 없이도 편집할 수 있어요)")
        t.done.connect(ok); t.failed.connect(fail)
        t.finished.connect(lambda: setattr(self, "_auto_task", None))
        self._auto_task = t
        t.start()

    def load_vts_for_editor(self):
        cfg = copy.deepcopy(self.cfg)

        def done(info):
            self.vts_info = info
            self.editor.set_vts_info(info)
        self._run_task(lambda: core.check_vts(cfg), done, (self.editor.b_vts,))

    # ---------------------------------------------------------------- 세션 시작/정지
    def _start_worker(self, factory, kind, on_snap):
        self.worker = SessionWorker(factory, kind)
        self.worker.snapshot.connect(on_snap)
        self.worker.failed.connect(lambda m: self.error(m))
        self.worker.finished.connect(self._worker_finished)
        self.worker.start()

    def _stop_worker(self):
        if self.worker:
            self.worker.stop()
            self.worker.wait(5000)

    def _worker_finished(self):
        kind = self.worker.kind if self.worker else None
        self.worker = None
        for b in self.run_cmd_btns:
            b.setEnabled(False)
        self.btn_pause.setText("⏸ 일시정지")
        for c in (self.chk_dry, self.chk_log):
            c.setEnabled(True)
        if self.cfg:     # 단축키로 바꾼 표정 on/off는 이번 실행에만 → 저장된 값으로 돌려놔요
            self.chk_triggers.blockSignals(True)
            self.chk_triggers.setChecked(bool(self.cfg.get("triggers_enabled", True)))
            self.chk_triggers.blockSignals(False)
        self.run_status.setText("멈춤"); theme.set_tone(self.run_status, "")
        self._extras_state("멈춤", "", "", False)
        self._render_next()
        self.btn_stream.setText("● 방송 녹화 시작")
        self.btn_stream_mark.setEnabled(False); self.btn_stream.setEnabled(True)
        self.run_preview.clear_image(); self.rec_preview.clear_image()
        if kind in ("record", "stream"):
            self.refresh_all()
        QTimer.singleShot(0, self._flush_settings)
        if self._go_real:       # 연습 → [실제로 실행하기]: 연습이 다 멈춘 뒤에 시작해요
            self._go_real = False
            QTimer.singleShot(0, self._start_real)

    def run_clicked(self):
        """위쪽 [▶ 시작] / [■ 정지]. 시작하면 실행 탭을 보여 줘요 (탭을 못 옮기면 시작하지 않아요: 녹화 중, 저장 안 한 변경)."""
        if not self._is_live():
            self.tabs.setCurrentWidget(self.tab_run)
            if self.tabs.currentWidget() is not self.tab_run:
                return
        self.toggle_run()

    def run_real(self):
        """[실제로 실행하기]: '연습'을 끄고 바로 시작해요. 연습이 돌고 있으면 멈춘 뒤에 이어서 시작해요."""
        if self._is_live():
            self._go_real = True
            self._stop_worker()
        else:
            self._start_real()

    def _start_real(self):
        if getattr(self, "_down", False) or self._is_live():
            return
        self.chk_dry.setChecked(False)
        self.toggle_run()

    def toggle_run(self):
        if self.worker and self.worker.kind == "live":
            self._stop_worker(); return
        if self.busy():
            return
        if self._save_timer.isActive() and not self.save_settings():    # 방금 바꾼 설정까지 저장하고 시작해요
            self.tabs.setCurrentWidget(self.tab_settings); return       # 잘못된 값은 설정 탭에 까닭이 나와요
        cfg = copy.deepcopy(self.cfg)
        cfg["triggers_enabled"] = self.chk_triggers.isChecked()
        dry, lg = self.chk_dry.isChecked(), self.chk_log.isChecked()
        self.practice = {"seen": [], "all": [], "ran": False} if dry else None
        self._start_worker(lambda: core.LiveSession(cfg, dry_run=dry, log_stream=lg), "live", self.on_live)
        self.btn_pause.setEnabled(True); self.btn_release.setEnabled(True)
        self.btn_mark.setEnabled(lg)
        for c in (self.chk_dry, self.chk_log):
            c.setEnabled(False)
        self.run_status.setText("시작하는 중…")
        self._render_next()
        self._extras_state("시작하는 중…", "", "", True)
        if self.mini:
            self.mini.show(); self.mini.raise_()

    @staticmethod
    def _no_face(s):
        """'얼굴 없음' 한 줄. 까닭을 알면 첫 문장만 붙여요 (무엇을 하면 되는지는 로그 줄과 녹화 화면에 나와요)."""
        why = (s.get("why") or "").split(". ")[0]
        return "얼굴 없음" + (f" ({why})" if why else "")

    def on_live(self, s):
        blocked = s["blocked"]
        if s["paused"]:
            st, col = "⏸ 일시정지", "warn"
        elif not s["triggers_on"]:
            st, col = "파라미터만", "ok"
        elif s["active"]:
            st, col = "켜짐: " + ", ".join(s["active"]), "accent"
        elif blocked:
            st, col = "✋ 수동 조작 양보 중", "warn"
        else:
            st, col = "대기 중", "accent"
        if s.get("dry"):
            st = "[연습] " + st
            self._practice_seen(s)
        self.run_status.setText(st); theme.set_tone(self.run_status, col)
        self.btn_pause.setText("▶ 다시 시작" if s["paused"] else "⏸ 일시정지")
        self.btn_mark.setEnabled(bool(s["logging"]))
        if self.chk_triggers.isChecked() != bool(s["triggers_on"]):   # 단축키로 바꿨을 때
            self.chk_triggers.blockSignals(True)
            self.chk_triggers.setChecked(bool(s["triggers_on"]))
            self.chk_triggers.blockSignals(False)
        sub = [f"{s['fps']:.0f} fps"]
        if blocked:
            sub.append("✋ 수동 조작 양보: " + ", ".join(f"{g} {t:.0f}초" for g, t in blocked.items()))
        if s["logging"]:
            sub.append(f"● 방송 녹화 중 (표시 {s['marks']})")
        if not s["face"]:
            sub.append(self._no_face(s))
        self.run_sub.setText("   ·   ".join(sub))
        self._extras_state(st, col, "   ·   ".join(sub), True)
        badge = "MANUAL" if blocked else ("REC" if s["logging"] else "")
        self.run_preview.show_image(s["image"], badge, "warn" if blocked else "rec")
        rows = []
        bgroups = {g for g in blocked}
        for g, members in s["groups"].items():
            for l in members:
                p = s["trigger_probs"][l]
                th = s.get("on_thresholds", {}).get(l)
                if g in bgroups:
                    rows.append((f"{l}  [{g}]", p, "bar_block", "양보 중", th))
                else:
                    rows.append((f"{l}  [{g}]", p, "bar_active" if l in s["active"] else "bar", None, th))
        shown = {l for m in s["groups"].values() for l in m}
        for l, p in s["probs"].items():
            if l not in shown:
                rows.append((f"{l}  [입력]", p, "bar_driver", None))
        self.bars_prob.set_rows(rows, s["on_threshold"])
        self.bars_param.set_rows([(k, v, *s["pranges"][k]) for k, v in s["values"].items()])

    def _practice_seen(self, s):
        """연습에서 한 번이라도 켜진 표정을 모아서 안내 카드에 보여 줘요 (바뀔 때만 다시 그려요)."""
        p = self.practice
        if p is None:
            return
        every = [l for m in s["groups"].values() for l in m] if s["triggers_on"] else []
        new = [l for l in s["active"] if l not in p["seen"]]
        if new or every != p["all"] or not p["ran"]:
            p["seen"] += new; p["all"] = every; p["ran"] = True
            self._render_guide(True, True)

    def toggle_stream(self):
        if self.worker and self.worker.kind == "stream":
            self._stop_worker(); return
        if self.busy():
            return
        cfg = copy.deepcopy(self.cfg)
        self._start_worker(lambda: core.StreamSession(cfg), "stream", self.on_stream)
        self.btn_stream.setText("■ 방송 녹화 정지"); self.btn_stream_mark.setEnabled(True)

    def on_stream(self, s):
        self.rec_preview.show_image(s["image"], f"● REC {s['minutes']:.1f}분")
        self.lbl_stream.setText(f"녹화 {s['minutes']:.1f}분   ·   표시 {s['marks']}회" + ("" if s["face"] else f"   ·   {self._no_face(s)}"))

    # ---------------------------------------------------------------- 학습·후보
    def _run_task(self, fn, on_done, buttons=()):
        if self.busy():
            return
        for b in buttons:
            b.setEnabled(False)

        def finish():
            for b in buttons:
                b.setEnabled(True)
            self.task = None
            self.refresh_all()
            QTimer.singleShot(0, self._flush_settings)
        self.task = TaskWorker(fn)
        self.task.done.connect(on_done)
        self.task.failed.connect(lambda m: self.error(m))
        self.task.finished.connect(finish)
        self.task.start()

    def train(self):
        if self.busy() or not self.show_train():
            return
        cfg = copy.deepcopy(self.cfg)
        self._run_task(lambda: core.train_model(cfg), self.on_trained, (self.btn_train, self.btn_retrain))

    def on_trained(self, res):
        self.train_result = res
        self.practice = None        # 새로 학습했으니 지난 연습 결과는 안 맞아요
        self._render_train()
        self.tbl_eval.setRowCount(0)
        for row in res["rows"]:
            r = self.tbl_eval.rowCount(); self.tbl_eval.insertRow(r)
            self.tbl_eval.setItem(r, 0, QTableWidgetItem(row["label"]))
            for j, (k, good_high) in enumerate((("recall", True), ("recall_talking", True), ("fp_talking", False), ("fp_other", False)), 1):
                v = row[k]
                it = QTableWidgetItem("-" if v is None else f"{v * 100:.0f}%")
                it.setTextAlignment(Qt.AlignCenter)
                if v is not None:
                    ok = v >= 0.9 if good_high else v <= 0.05
                    it.setBackground(theme.qc("ok_bg" if ok else "bad_bg"))
                self.tbl_eval.setItem(r, j, it)

    def _checked_sessions(self):
        out = []
        for i in range(self.lst_sessions.count()):
            it = self.lst_sessions.item(i)
            if it.data(Qt.UserRole) and it.checkState() == Qt.Checked:
                out.append(it.data(Qt.UserRole))
        return out

    def mine(self):
        sess = self._checked_sessions()
        if not sess:
            self.error("분석할 방송 녹화를 골라 주세요.", "알림"); return
        cfg = copy.deepcopy(self.cfg)
        self._run_task(lambda: core.mine(cfg, sessions=sess, open_browser=True), self.on_mined, (self.btn_mine,))

    def on_mined(self, path):
        self.last_review = path
        self.btn_reopen.setEnabled(True)

    def reopen_review(self):
        if self.last_review:
            webbrowser.open(Path(self.last_review).resolve().as_uri())

    def apply_review(self):
        start = str(Path.home() / "Downloads")
        path, _ = QFileDialog.getOpenFileName(self, "review.json 선택", start, "검토 결과 (*.json)")
        if not path:
            return
        cfg = copy.deepcopy(self.cfg)  # 작업 스레드가 고치는 설정은 화면의 설정과 따로 (끝나면 다시 불러와요)

        def done(res):
            counts, added = res
            msg = "추가된 프레임:\n" + "\n".join(f"  {k}: +{v}" for k, v in sorted(counts.items()))
            if added:
                msg += "\n\n새 레이블: " + ", ".join(a for a, _ in added) + "\n(설정 → 고급 편집에서 action을 지정해야 발동돼요)"
            retrain = QMessageBox.question(self, "반영 완료", msg + "\n\n지금 다시 학습할까요?") == QMessageBox.Yes
            self.reload_config()
            if retrain:
                QTimer.singleShot(400, self.train)  # 반영 작업 스레드가 끝난 뒤 학습
        self._run_task(lambda: core.apply_review(cfg, path), done, (self.btn_apply,))

    # ---------------------------------------------------------------- 설정
    def save_settings(self):
        """설정 탭 값을 config.json에 저장해요 (바꾸면 자동으로 불려요). 문제는 알림창 대신 탭 안에 보여 줘요."""
        self._save_timer.stop()
        state = self.lbl_settings_state
        if self._settings_blocked():
            self._settings_pending = True
            state.setText(theme.span("실행·녹화·학습 중이라 멈추면 저장할게요.", "warn"))
            return False
        c = json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))
        core.fill_defaults(c)
        old_src = c["input"]["source"]
        c["input"]["source"] = self.cmb_source.currentData()
        c["camera"] = self.spn_cam.value(); c["input"]["vts_fps"] = self.spn_vfps.value()
        c["vts"]["host"] = self.txt_host.text().strip() or "localhost"; c["vts"]["port"] = self.spn_port.value()
        d = c["detection"]
        old = {k: float(d[k]) for k in core.TRIGGER_KEYS}
        d["on_threshold"], d["off_threshold"] = round(self.dsp_on.value(), 3), round(self.dsp_off.value(), 3)
        d["hold_sec"], d["min_active_sec"] = round(self.dsp_hold.value(), 3), round(self.dsp_min.value(), 2)
        d["smoothing_sec"], d["cooldown_sec"] = round(self.dsp_smooth.value(), 3), round(self.dsp_cool.value(), 2)
        problem = None
        if d["off_threshold"] >= d["on_threshold"]:
            problem = "꺼지는 기준은 켜지는 기준보다 낮아야 해요."
        else:
            bad = core.apply_common_triggers(c, old)
            if bad:
                problem = f"'{bad}' 표정은 꺼지는 기준이 켜지는 기준보다 높아져요. [① 표정·움직임] 탭에서 그 표정 값을 먼저 바꿔 주세요."
        c["manual"]["enabled"], c["manual"]["hold_sec"] = self.chk_manual.isChecked(), self.dsp_manual.value()
        c["hotkeys"]["enabled"] = self.chk_hk.isChecked()
        c.setdefault("ui", {})["theme"] = self.cmb_theme.currentData()
        c["ui"]["mini_window"], c["ui"]["tray"] = self.chk_mini.isChecked(), self.chk_tray.isChecked()
        combos = {}
        for a, e in self.txt_hk.items():
            t = e.combo.strip()
            if t and t in combos and not problem:
                problem = f"'{ACTION_LABELS[a]}'와 '{ACTION_LABELS[combos[t]]}'의 단축키가 같아요. 하나를 바꿔 주세요."
            combos[t] = a
            c["hotkeys"][a] = t
        o = c["obs"]
        o.update(self._obs_form())
        if o["enabled"] and not o["source"] and not problem:
            problem = "OBS 화면을 쓰려면 받을 소스를 골라 주세요. [OBS 소스 목록 불러오기]를 누르면 고를 수 있어요."
        if problem:
            state.setText(theme.span("저장하지 못했어요: " + problem, "bad"))
            return False
        self._settings_pending = False
        core.save_password(self.txt_obs_pw.text())   # 비밀번호는 config.json이 아니라 data 폴더에
        core.save_config(c)
        src_changed = old_src != c["input"]["source"]
        core.log("[안내] 설정을 저장했어요." + ("  입력 방식을 바꿨어요: 이 방식으로 녹화·학습을 해야 실행할 수 있어요." if src_changed else ""))
        try:
            self.cfg = core.load_config()
        except AppError as e:
            self.error(str(e)); return False
        self.rec_shim.cfg = copy.deepcopy(self.cfg)
        self.txt_json.setPlainText(core.CONFIG_PATH.read_text(encoding="utf-8"))
        # 공통 기준을 바꾸면 표정마다의 값도 같이 바뀌어요 → [① 표정·움직임] 탭이 옛 값을 다시 저장하지 않게 새로 읽어요
        common_changed = any(abs(old[k] - float(self.cfg["detection"][k])) > 1e-6 for k in core.TRIGGER_KEYS)
        if (src_changed or common_changed) and not self.editor.dirty:
            self.editor.load(self.cfg)
        if src_changed:
            self.train_result = None
        self.refresh_all()
        state.setText(theme.span("✓ 저장했어요", "ok") + (" — 이 입력 방식으로 다시 녹화·학습해 주세요." if src_changed else ""))
        return True

    def _obs_form(self):
        return {"enabled": self.chk_obs.isChecked(), "use_in_run": self.chk_obs_run.isChecked(),
                "host": self.txt_obs_host.text().strip() or "localhost", "port": self.spn_obs_port.value(),
                "source": self.cmb_obs_src.currentText().strip()}

    def check_obs(self):
        ocfg = dict(self.cfg["obs"], **self._obs_form())
        pw = self.txt_obs_pw.text().strip()

        def done(res):
            cur = self.cmb_obs_src.currentText()
            self.cmb_obs_src.clear(); self.cmb_obs_src.addItems(res["sources"]); self.cmb_obs_src.setEditText(cur)
            msg = f"OBS에 연결했어요. 소스 {len(res['sources'])}개를 목록에 넣었어요."
            if res["ms"] is not None:   # 소스를 골라 두었으면 obs_check가 한 장 받아 봐요 (없는 소스면 오류로 알려요)
                msg += (f"\n\n‘{ocfg['source']}’ 화면 한 장에 {res['ms']:.0f}ms 걸렸어요"
                        + (f" ({res['size'][0]}×{res['size'][1]})" if res.get("size") else "") + ".")
                if res["ms"] > core.SLOW_SEC * 1000:
                    msg += "\nOBS가 바쁜 편이에요. 실제로 받을 때는 간격을 스스로 늘려서 방송에 부담을 주지 않아요."
            else:
                msg += "\n\n받을 소스를 목록에서 골라 주세요. 고르면 바로 저장돼요."
            QMessageBox.information(self, "OBS 연결 확인", msg)
        self._run_task(lambda: core.obs_check(ocfg, pw), done, (self.btn_obs_check,))

    def save_json(self):
        if self.worker and self.worker.isRunning():
            self.error("실행/녹화를 멈춘 뒤 저장해 주세요.", "알림"); return
        try:
            c = json.loads(self.txt_json.toPlainText())
            core.fill_defaults(c)
            core.use_source(c["input"]["source"])
            core.validate_motions(c)
        except json.JSONDecodeError as e:
            self.error(f"JSON 형식 오류 ({e.lineno}번째 줄, {e.colno}번째 글자): {e.msg}"); return
        except AppError as e:
            self.error(str(e)); return
        finally:
            core.use_source(self.cfg["input"]["source"])
        core.CONFIG_PATH.write_text(self.txt_json.toPlainText(), encoding="utf-8")
        core.log("[안내] config.json을 저장했어요.")
        self.reload_config()

    def show_vts_list(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["vts"]["host"] = self.txt_host.text().strip() or "localhost"; cfg["vts"]["port"] = self.spn_port.value()

        def done(res):
            hk, ex, inputs = res
            dlg = QDialog(self); dlg.setWindowTitle("VTube Studio 목록"); dlg.resize(620, 560)
            v = QVBoxLayout(dlg); t = QPlainTextEdit(); t.setReadOnly(True); v.addWidget(t)
            lines = ["[핫키]  action.type = \"hotkey\", action.name에 사용"]
            lines += [f"  {h['name']:<26} {h.get('type', '')}" for h in hk]
            lines += ["", "[표정 파일]  action.type = \"expression\", action.file에 사용"]
            lines += [f"  {e['file']:<32} {'[켜짐]' if e.get('active') else ''}" for e in ex]
            lines += ["", ("[VBridger 입력값]  지금 입력(VBridger)에서 학습에 쓰이고" if core.SOURCE == "vbridger" else
                           "[VTS 입력값]  입력 소스가 VTS일 때 학습에 쓰이고") + ", motions에서 \"in:이름\"으로 쓸 수 있어요"]
            lines += ["  " + ", ".join(inputs)]
            t.setPlainText("\n".join(lines)); dlg.exec()
        self._run_task(lambda: core.list_vts(cfg), done)

    def open_wizard(self):
        from wizard import SetupWizard
        if self.rec_running():
            self.rec_page.leave(); self._rec_ui()
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, "마법사", "실행/녹화를 멈추고 마법사를 열까요?") != QMessageBox.Yes:
                return
            self._stop_worker()
        if self.task and self.task.isRunning():
            self.error("학습/후보 찾기가 끝난 뒤 열어 주세요.", "알림"); return
        dlg = SetupWizard(self, self.cfg)
        self.wizard = dlg
        dlg.exec()
        self.wizard = None
        if dlg.vts_info:
            self.vts_info = dlg.vts_info
            self.editor.vts_info = dlg.vts_info
        self.editor.dirty = False
        self.practice = None
        self.reload_config()
        if dlg.result_action in ("test", "run"):
            self.tabs.setCurrentWidget(self.tab_run)
            self.chk_dry.setChecked(dlg.result_action == "test")
            self.chk_log.setChecked(False)
            QTimer.singleShot(300, self.toggle_run)

    def shutdown(self):
        """백그라운드 작업을 모두 멈춰요. 돌고 있는 채로 끝나면 Qt가 프로그램을 강제 종료해요."""
        if getattr(self, "_down", False):
            return
        self._down = True
        self._go_real = False
        if self.watcher:
            self.watcher.stop(); self.watcher.wait(3000)
        if getattr(self, "_auto_task", None):
            self._auto_task.wait(3000)
        if getattr(self, "wizard", None):
            for p in self.wizard.pages:
                p.leave()
        self.rec_page.leave()
        self._stop_worker()
        if self.tray:
            self.tray.hide()
        if self.mini:
            self.mini.close()
        from gui_common import stop_all_threads
        left = stop_all_threads(8000)   # 표정 목록 불러오기·학습 등 남은 작업까지 모두
        if left:
            core.log(f"[종료] 끝나지 않은 작업 {len(left)}개: {[type(t).__name__ for t in left]}")
        self._left_threads = left

    def closeEvent(self, e):
        self.shutdown()
        e.accept()


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    core.fix_console_encoding()
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("vtsauto.expression")
        except Exception:
            pass
    core.enable_file_log()
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    def qt_msg(mode, ctx, text):  # GUI exe는 콘솔이 없어서 Qt 경고·치명 오류를 로그 파일로 보내요
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            if "propagateSizeHints" not in text:
                core.log(f"[Qt] {text}")
    qInstallMessageHandler(qt_msg)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("VTS Auto Expression")
    if sys.platform == "win32":
        app.setFont(QFont("Malgun Gothic", 9))
    w = MainWindow()
    app.aboutToQuit.connect(w.shutdown)
    w.show()
    shot = os.environ.get("VTSAUTO_SMOKE_SCREENSHOT")
    if shot:  # 패키징 점검용: 창을 띄우고 화면을 저장한 뒤 정상 종료
        def finish():
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.grab().save(shot.replace(".png", "-dialog.png"))
                modal.reject()
            w.tabs.setCurrentWidget(w.editor)
            QTimer.singleShot(500, lambda: (w.grab().save(shot), core.log("[점검] 화면 저장 완료"), w.close(), app.quit()))
        QTimer.singleShot(3000, finish)
    rc = app.exec()
    w.shutdown()
    # 이제부터 로그는 파일·콘솔로만 보내요. 종료 중에 Qt가 남기는 경고가 사라지는 로그 창에 쓰면 프로그램이 죽어요.
    core.set_log_handler(None)
    from gui_common import running_threads
    left = running_threads()
    core.log(f"[종료] 정상 종료 (코드 {rc})" + (f", 끝나지 않은 작업 {len(left)}개는 기다리지 않고 종료" if left else ""))
    if left:
        # 작업이 돌고 있는 채로 Qt 정리가 시작되면 'QThread: Destroyed while thread is still running'으로
        # 강제 종료돼요. 로그를 저장한 뒤 정리 단계를 건너뛰고 바로 끝내요.
        try:
            sys.stdout and sys.stdout.flush()
            sys.stderr and sys.stderr.flush()
        except Exception:
            pass
        if sys.platform == "win32":
            # 윈도우의 os._exit는 DLL 정리를 하다가 아직 도는 작업 때문에 Qt가 죽어요(access violation).
            # 정리 단계 없이 바로 끝내요.
            try:
                import ctypes
                from ctypes import wintypes
                k32 = ctypes.WinDLL("kernel32")
                k32.GetCurrentProcess.restype = wintypes.HANDLE
                k32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
                k32.TerminateProcess(k32.GetCurrentProcess(), rc)
            except Exception:
                pass
        os._exit(rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
