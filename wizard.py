"""첫 실행 마법사: VTS 연결 → 입력 방식 → 표정 고르기 → 안내 녹화 → 자동 학습 → 완료"""
import copy
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QRadioButton, QSpinBox, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import gui_theme as theme
import vts_core as core
from gui_common import Preview, SessionWorker, TaskWorker, judge_row, pretty_combo

TALK_TEXT = ("“안녕하세요, 오늘 방송에 와 주셔서 고마워요. 채팅 하나하나 다 읽고 있어요. "
             "오늘은 어떤 게임을 해 볼까요? 다들 저녁은 맛있게 먹었나요?”")
RESERVED = {"neutral", "talking", "other"}


def big(text, size=15, bold=True):
    l = QLabel(text)
    l.setWordWrap(True)
    f = l.font(); f.setPointSize(size); f.setBold(bold); l.setFont(f)
    return l


def para(text, tone="strong"):
    l = QLabel(text)
    l.setWordWrap(True)
    l.setTextFormat(Qt.RichText)
    return theme.set_tone(l, tone)


def card(widget_or_layout, soft=False):
    f = QFrame()
    f.setObjectName("card")         # 색은 gui_theme QSS (soft = 조금 옅은 배경)
    f.setProperty("soft", bool(soft))
    v = QVBoxLayout(f); v.setContentsMargins(14, 12, 14, 12)
    if isinstance(widget_or_layout, QWidget):
        v.addWidget(widget_or_layout)
    else:
        v.addLayout(widget_or_layout)
    return f


def default_name(file):
    stem = Path(file).name.replace(".exp3.json", "")
    return stem.strip() or "표정"


class Page(QWidget):
    title = ""

    def __init__(self, wiz):
        super().__init__()
        self.wiz = wiz

    def enter(self):
        pass

    def leave(self):
        pass

    def can_next(self):
        return True

    def on_next(self):
        """다음으로 넘어가기 전에 적용. False면 넘어가지 않음."""
        return True


# ----------------------------------------------------------------------------
class WelcomePage(Page):
    title = "시작하기"

    def __init__(self, wiz):
        super().__init__(wiz)
        v = QVBoxLayout(self)
        v.addWidget(big("표정만으로 VTube Studio 표정을 켜 볼까요?", 18))
        v.addSpacing(6)
        v.addWidget(para("이 도구는 <b>내 얼굴을 몇 초씩 녹화해서 배운 뒤</b>, 방송 중에 그 표정을 지으면 "
                         "VTube Studio의 표정(예: XD, 하트눈, 볼 빨개짐)을 <b>버튼 없이 자동으로</b> 켜고 꺼요."))
        v.addSpacing(10)
        steps = QVBoxLayout()
        for i, (t, d) in enumerate([
            ("VTube Studio 연결", "VTS에서 허용 버튼 한 번"),
            ("입력 방식 고르기", "보통은 그대로 두면 돼요"),
            ("자동으로 켤 표정 고르기", "VTS에 만들어 둔 표정 중에서"),
            ("표정 녹화", "표정마다 10초 정도, 화면 안내를 따라 하면 돼요"),
            ("자동 학습", "기다리기만 하면 돼요"),
        ], 1):
            steps.addWidget(para(f"<b>{i}. {t}</b> &nbsp; " + theme.span(d, "faint")))
        v.addWidget(card(steps))
        v.addSpacing(8)
        v.addWidget(para("모두 합쳐 <b>10분 정도</b> 걸려요. 녹화한 얼굴 데이터는 <b>이 컴퓨터에만</b> 저장되고 어디에도 보내지 않아요.",
                         "muted"))
        v.addStretch(1)


# ----------------------------------------------------------------------------
class ConnectPage(Page):
    title = "VTube Studio 연결"

    def __init__(self, wiz):
        super().__init__(wiz)
        v = QVBoxLayout(self)
        v.addWidget(big("VTube Studio와 연결할게요"))
        v.addWidget(para(
            "<b>1.</b> VTube Studio를 켜고 모델을 불러와 주세요.<br>"
            "<b>2.</b> VTS 설정(톱니바퀴) 화면 맨 아래쪽의 <b>‘Start API (allow plugins)’</b>를 켜 주세요.<br>"
            "<b>3.</b> 아래 <b>[연결하기]</b>를 누르면 VTS 화면에 허용 창이 떠요. <b>‘Allow’</b>를 눌러 주세요."))
        row = QHBoxLayout()
        self.btn = QPushButton("연결하기"); self.btn.setMinimumHeight(40); self.btn.setMinimumWidth(160)
        self.btn.clicked.connect(self.connect)
        row.addWidget(self.btn)
        row.addSpacing(12)
        row.addWidget(QLabel("주소"))
        self.host = QLineEdit(wiz.cfg["vts"]["host"]); self.host.setMaximumWidth(150)
        self.port = QSpinBox(); self.port.setRange(1, 65535); self.port.setValue(int(wiz.cfg["vts"]["port"]))
        row.addWidget(self.host); row.addWidget(QLabel("포트")); row.addWidget(self.port); row.addStretch(1)
        v.addLayout(row)
        self.status = para("", "strong")
        v.addWidget(card(self.status))
        v.addStretch(1)
        self.ok = False
        self.task = None
        self._show_idle()

    def _show_idle(self):
        self.status.setText("아직 연결하지 않았어요.")

    def connect(self):
        self.wiz.cfg["vts"]["host"] = self.host.text().strip() or "localhost"
        self.wiz.cfg["vts"]["port"] = self.port.value()
        self.btn.setEnabled(False); self.btn.setText("연결 중… VTS에서 Allow를 눌러 주세요")
        self.status.setText("VTS에 연결하는 중이에요. 처음이면 <b>VTS 화면에 뜬 허용 창</b>에서 Allow를 눌러 주세요.")
        cfg = copy.deepcopy(self.wiz.cfg)
        self.task = TaskWorker(lambda: core.check_vts(cfg))
        self.task.done.connect(self._done)
        self.task.failed.connect(self._failed)
        self.task.finished.connect(lambda: (self.btn.setEnabled(True), self.btn.setText("다시 확인하기")))
        self.task.start()

    def _done(self, info):
        self.wiz.vts_info = info
        ex = info.get("expressions", [])
        lines = [f"<span style='color:{theme.c('ok')}; font-size:15px'><b>✓ 연결됐어요</b></span>"]
        lines.append(f"모델: <b>{info.get('model') or '(이름 없음)'}</b>" if info.get("model_loaded") else
                     theme.span("VTS에 모델이 불러와져 있지 않아요. 모델을 불러온 뒤 [다시 확인하기]를 눌러 주세요.", "bad"))
        lines.append(f"VTS에 만들어 둔 표정: <b>{len(ex)}개</b>" + ("" if ex else
                     " &nbsp;" + theme.span("← 자동으로 켤 표정이 없어요. VTS의 표정(Expression) 편집에서 먼저 만들어 주세요.", "bad")))
        ff = info.get("face_found")
        if info.get("vbridger_sending"):
            lines.append(f"VBridger: <b>연결됨</b> (받는 값 {len(info.get('vbridger_inputs', []))}개) — 다음 단계에서 VBridger를 고르세요")
        else:
            used = info.get("vbridger_found")      # 연결한 적은 있지만 지금은 꺼져 있거나 보내지 않아요 (이름은 VTS에 남아요)
            if used:
                lines.append("VBridger: " + theme.span("값이 안 와요", "warn") +
                             " (VBridger를 쓴다면 VBridger 화면의 얼굴이 움직이는지, Connect → Start Sending을 눌렀는지 본 뒤 "
                             "[다시 확인하기]를 눌러 주세요)")
            if ff is True:
                lines.append("얼굴 트래킹: <b>인식 중</b>")
            elif ff is False:
                lines.append("얼굴 트래킹: " + theme.span("얼굴이 안 보여요", "warn") +
                             f" ({'VTS 트래킹을 쓴다면 ' if used else ''}VTS에서 카메라/아이폰 트래킹을 켜 주세요)")
        self.status.setText("<br>".join(lines))
        self.ok = bool(info.get("model_loaded", True)) and bool(ex)
        self.wiz.update_nav()

    def _failed(self, msg):
        self.ok = False
        from gui_common import friendly_error
        head, todo, _ = friendly_error(msg)
        known = head != msg.split("\n\n")[0].split("\n")[0]
        self.status.setText(theme.span("연결하지 못했어요", "bad", bold=True) + "<br>"
                            + (f"{head}<br><br>{todo}" if known else
                               msg.split("\n\n")[0].replace("\n", "<br>")
                               + "<br><br>VTS가 켜져 있는지, ‘Start API (allow plugins)’가 켜져 있는지, "
                                 "포트 번호가 VTS 설정과 같은지 확인해 주세요."))
        self.wiz.update_nav()

    def can_next(self):
        return self.ok

    def leave(self):
        if self.task and self.task.isRunning():
            self.task.wait(200)


# ----------------------------------------------------------------------------
class InputPage(Page):
    title = "입력 방식"

    def __init__(self, wiz):
        super().__init__(wiz)
        v = QVBoxLayout(self)
        v.addWidget(big("얼굴 움직임을 어디서 받을까요?"))
        v.addWidget(para("잘 모르겠으면 <b>추천</b>을 그대로 두세요.", "muted"))
        self.grp = QButtonGroup(self)
        self.r_vts = QRadioButton("VTube Studio 트래킹 사용  (추천)")
        self.r_vb = QRadioButton("VBridger 사용")
        self.r_cam = QRadioButton("웹캠을 직접 사용  (고급)")
        for r in (self.r_vts, self.r_vb, self.r_cam):
            f = r.font(); f.setPointSize(12); f.setBold(True); r.setFont(f)
            self.grp.addButton(r)
        v.addWidget(card(self._opt(self.r_vts,
            "VTS가 이미 쓰고 있는 트래킹(웹캠·아이폰·안드로이드)을 그대로 받아요. 카메라를 따로 열지 않아서 "
            "<b>VTS와 부딪히지 않고</b>, 고개 기울이기 같은 동작도 배울 수 있어요.")))
        v.addWidget(card(self._opt(self.r_vb,
            "아이폰·안드로이드·웹캠 트래킹을 <b>VBridger</b>로 보내고 있다면 고르세요. VBridger가 VTS로 보내는 값을 그대로 받아요. "
            "VBridger에서 <b>Connect</b>와 <b>Start Sending</b>을 먼저 눌러 두세요. "
            "VBridger 설정 파일을 바꾸면 다시 녹화·학습해야 해요."), soft=True))
        self.cam_card = card(self._opt(self.r_cam,
            "이 도구가 웹캠을 직접 열어서 얼굴을 더 세밀하게(51가지 값) 읽어요. 대신 <b>VTS가 같은 웹캠을 쓰고 있으면 "
            "카메라를 열 수 없어요</b>. VTS는 아이폰 트래킹, 이 도구는 웹캠처럼 나눠 쓸 때 고르세요."), soft=True)
        v.addWidget(self.cam_card)
        # 웹캠 직접 입력은 숨겨요. 이미 웹캠을 쓰는 설정일 때만 보여요.
        self.cam_card.setVisible(wiz.cfg["input"]["source"] == "webcam")
        self.warn = para("", "warn"); v.addWidget(self.warn)
        v.addStretch(1)
        {"webcam": self.r_cam, "vbridger": self.r_vb}.get(wiz.cfg["input"]["source"], self.r_vts).setChecked(True)

    def _opt(self, radio, desc):
        l = QVBoxLayout(); l.addWidget(radio); d = para(desc, "body"); d.setContentsMargins(26, 0, 0, 0); l.addWidget(d)
        return l

    def enter(self):
        info = self.wiz.vts_info or {}
        if info.get("vbridger_sending"):
            if not self._vb_auto:
                self._vb_auto = True
                self.r_vb.setChecked(True)
            self.warn.setText("VBridger가 연결돼 있어서 VBridger를 골라 뒀어요.")
        elif info.get("vbridger_found"):
            self.warn.setText("지금은 VBridger에서 값이 안 와요. VBridger를 쓰려면 VBridger에서 Connect → Start Sending을 누른 뒤 "
                              "이전 단계에서 다시 확인하세요.")
        elif info.get("vbridger_custom"):
            makers = sorted({by for n, by in info.get("custom_inputs", []) if n in info["vbridger_custom"]})
            self.warn.setText(f"VBridger는 안 보이지만 다른 플러그인 값이 있어요 ({', '.join(makers)}). "
                              "VBridger를 쓰려면 VBridger에서 Connect → Start Sending을 누른 뒤 이전 단계에서 다시 확인하세요.")
        elif info and not info.get("inputs"):
            self.warn.setText("VTS에서 트래킹 값을 받지 못했어요. VTS에서 카메라나 아이폰 트래킹이 켜져 있는지 확인해 주세요.")
        else:
            self.warn.setText("")

    _vb_auto = False

    def on_next(self):
        src = "webcam" if self.r_cam.isChecked() else ("vbridger" if self.r_vb.isChecked() else "vts")
        info = self.wiz.vts_info or {}
        if src == "vbridger" and info and not info.get("vbridger_custom"):
            QMessageBox.warning(self, "VBridger 값이 없어요",
                                "VTS에서 VBridger 값을 찾지 못했어요.\n\n"
                                "1. VBridger에서 'Connect'를 누르고 VTS에서 플러그인을 '허용'했는지\n"
                                "2. VBridger에서 'Start Sending'을 눌렀는지 확인한 뒤,\n"
                                "이전 단계로 돌아가 [다시 확인하기]를 눌러 주세요.")
            return False
        self.wiz.cfg["input"]["source"] = src
        core.use_source(src)
        return True


# ----------------------------------------------------------------------------
class ExprPage(Page):
    title = "표정 고르기"

    def __init__(self, wiz):
        super().__init__(wiz)
        v = QVBoxLayout(self)
        v.addWidget(big("어떤 VTS 표정을 자동으로 켤까요?"))
        v.addWidget(para("VTS에 만들어 둔 표정이에요. 자동으로 켤 표정을 체크하고, 알아보기 쉬운 <b>이름</b>을 붙여 주세요. "
                         "다음 단계에서 표정마다 <b>그 표정을 짓는 내 얼굴</b>을 10초씩 녹화해요.", "body"))
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["사용", "VTS 표정", "이름 (내가 알아볼 이름)", "말하면서도 켜기"])
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents); h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl.verticalHeader().hide()
        self.tbl.setSelectionMode(QAbstractItemView.NoSelection)
        v.addWidget(self.tbl, 1)
        v.addWidget(para("<b>말하면서도 켜기</b>: 웃음처럼 말하면서도 짓는 표정이면 체크하세요. "
                         "입을 크게 벌리거나 삐죽 내미는 것처럼 <b>입 모양이 핵심인 표정은 체크하지 마세요</b>.", "muted"))
        self.err = para("", "bad"); v.addWidget(self.err)
        self.rows = []
        self.loaded_for = None

    def enter(self):
        info = self.wiz.vts_info or {}
        files = [e["file"] for e in info.get("expressions", [])]
        if self.loaded_for == files:
            return
        self.loaded_for = files
        existing = {}
        for l in self.wiz.cfg["labels"]:
            acts = l.get("action")
            acts = acts if isinstance(acts, list) else ([acts] if acts else [])
            for a in acts:
                if a.get("type") == "expression":
                    existing[a["file"]] = l
        self.tbl.setRowCount(0)
        self.rows = []
        for f in files:
            r = self.tbl.rowCount(); self.tbl.insertRow(r)
            use = QCheckBox(); use.setChecked(f in existing)
            w = QWidget(); hl = QHBoxLayout(w); hl.addWidget(use); hl.setAlignment(Qt.AlignCenter); hl.setContentsMargins(0, 0, 0, 0)
            self.tbl.setCellWidget(r, 0, w)
            it = QTableWidgetItem(f); it.setFlags(Qt.ItemIsEnabled); self.tbl.setItem(r, 1, it)
            name = QLineEdit(existing[f]["name"] if f in existing else default_name(f))
            self.tbl.setCellWidget(r, 2, name)
            talk = QCheckBox(); talk.setChecked(bool(existing.get(f, {}).get("allow_talking")))
            w2 = QWidget(); hl2 = QHBoxLayout(w2); hl2.addWidget(talk); hl2.setAlignment(Qt.AlignCenter); hl2.setContentsMargins(0, 0, 0, 0)
            self.tbl.setCellWidget(r, 3, w2)
            for wdg in (use, name, talk):
                (wdg.toggled if isinstance(wdg, QCheckBox) else wdg.textChanged).connect(lambda *_: self.wiz.update_nav())
            self.rows.append((f, use, name, talk))
            self.tbl.setRowHeight(r, 34)

    def selected(self):
        return [(f, n.text().strip(), t.isChecked()) for f, u, n, t in self.rows if u.isChecked()]

    def can_next(self):
        sel = self.selected()
        names = [n for _, n, _ in sel]
        err = ""
        if not sel:
            err = "자동으로 켤 표정을 하나 이상 골라 주세요."
        elif any(not n for n in names):
            err = "이름이 비어 있는 표정이 있어요."
        elif len(set(names)) != len(names):
            err = "같은 이름이 두 번 쓰였어요."
        elif any(n.lower() in RESERVED for n in names):
            err = "neutral, talking, other는 쓸 수 없는 이름이에요."
        self.err.setText(err)
        return not err

    def on_next(self):
        cfg = self.wiz.cfg
        sel = self.selected()
        chosen_files = {f for f, _, _ in sel}
        keep = []  # 마법사가 다루지 않는 레이블(핫키 액션, 모션 입력 전용 등)은 그대로 둬요
        for l in cfg["labels"]:
            if l["name"] in ("neutral", "talking"):
                continue
            acts = l.get("action")
            acts = acts if isinstance(acts, list) else ([acts] if acts else [])
            if any(a.get("type") == "expression" for a in acts):
                continue
            if l["name"] in {n for _, n, _ in sel}:
                continue
            keep.append(l)
        labels = [{"key": "0", "name": "neutral"}, {"key": "1", "name": "talking"}]
        for f, n, talk in sel:
            lab = {"key": "", "name": n, "group": "face", "action": {"type": "expression", "file": f}}
            if talk:
                lab["allow_talking"] = True
            labels.append(lab)
        labels += keep
        used = set()
        for l in labels:  # 키 다시 매기기
            k = str(l.get("key", ""))
            if not k or k in used or k in "mpqs":
                k = next(c for c in "0123456789abcdefghijklnortuvwxyz" if c not in used)
            l["key"] = k; used.add(k)
        cfg["labels"] = labels
        self.wiz.save_cfg()
        return True


# ----------------------------------------------------------------------------
class RecordPage(Page):
    title = "표정 녹화"
    done_text = "모든 표정을 녹화했어요! <b>[다음]</b>을 눌러 학습하세요."
    TARGET = {"neutral": 450, "talking": 450}
    DEFAULT_TARGET = 300
    recounted = Signal()       # 입력을 켜면서 녹화 파일이 바뀜 (VBridger 설정이 달라졌을 때)

    def __init__(self, wiz):
        super().__init__(wiz)
        h = QHBoxLayout(self)
        left = QVBoxLayout(); h.addLayout(left, 3)
        self.preview = Preview(); left.addWidget(self.preview, 1)
        self.face = para("", "bad"); left.addWidget(self.face)
        right = QVBoxLayout(); h.addLayout(right, 2)
        self.lst = QListWidget(); self.lst.setMaximumHeight(190)
        self.lst.currentRowChanged.connect(self._select)
        right.addWidget(self.lst)
        self.lbl_title = big("", 16); right.addWidget(self.lbl_title)
        self.lbl_inst = para(""); right.addWidget(card(self.lbl_inst))
        self.big = big("", 28); self.big.setAlignment(Qt.AlignCenter); right.addWidget(self.big)
        self.bar = QProgressBar(); self.bar.setTextVisible(True); self.bar.setMinimumHeight(22); right.addWidget(self.bar)
        row = QHBoxLayout()
        self.btn_start = QPushButton("● 녹화 시작"); self.btn_start.setMinimumHeight(38)
        self.btn_start.clicked.connect(self.start_rec)
        self.btn_redo = QPushButton("다시 녹화"); self.btn_redo.clicked.connect(self.redo)
        self.btn_skip = QPushButton("이 표정 건너뛰기"); self.btn_skip.clicked.connect(self.skip)
        row.addWidget(self.btn_start, 2); row.addWidget(self.btn_redo, 1); row.addWidget(self.btn_skip, 1)
        right.addLayout(row)
        right.addStretch(1)
        self.worker = None
        self.steps = []
        self.cur = 0
        self.counts = {}
        self.base = 0
        self.recording = False
        self.count_left = 0
        self.skipped = set()
        self.timer = QTimer(self); self.timer.timeout.connect(self._tick)

    # ---- 단계 구성
    def _build_steps(self):
        cfg = self.wiz.cfg
        det = core.detected_labels(cfg)
        steps = [("neutral", "평소 얼굴",
                  "방송할 때처럼 <b>편하게 화면을 바라봐 주세요</b>. 눈은 평소처럼 깜빡이고, 고개도 살짝살짝 움직여도 좋아요."),
                 ("talking", "말하는 얼굴",
                  f"아래 문장을 <b>소리 내서 천천히</b> 읽어 주세요. 다 읽으면 처음부터 다시 읽으면 돼요.<br><br>"
                  f"<span style='font-size:14px'>{TALK_TEXT}</span>")]
        for l in cfg["labels"]:
            if l["name"] in det:
                file = ""
                a = l.get("action")
                if isinstance(a, dict) and a.get("type") == "expression":
                    file = a["file"]
                extra = ("<br>이 표정은 <b>말하면서도 켜지게</b> 했으니, 중간에 그 표정으로 몇 마디 해 주면 더 좋아요."
                         if l.get("allow_talking") else "")
                what = (f"VTS 표정 <b>{file}</b>을 켜고 싶을 때 지을 <b>내 표정</b>을 지어 주세요. " if file else
                        f"<b>‘{l['name']}’</b> 얼굴을 지어 주세요. 이 얼굴은 표정을 켜는 대신 <b>꼬리·귀 같은 움직임</b>에 쓰여요. ")
                steps.append((l["name"], f"‘{l['name']}’ 표정",
                              what + f"녹화하는 동안 <b>고개를 살짝 돌리거나 세기를 조금씩 바꿔 주면</b> 실전에서 더 잘 잡혀요.{extra}"))
        return steps

    def target(self, name):
        return self.TARGET.get(name, self.DEFAULT_TARGET)

    def enter(self):
        self.steps = self._build_steps()
        names = {s[0] for s in self.steps} | {"other"}
        self.counts = core.sample_counts()
        stale = sorted(set(self.counts) - names)
        if stale and QMessageBox.question(
                self, "이전 녹화 정리",
                "지금은 쓰지 않는 예전 표정 녹화가 있어요:\n  " + ", ".join(stale) +
                "\n\n지울까요? (남겨 두면 '아무 표정도 아님'으로 학습돼요)") == QMessageBox.Yes:
            core.delete_samples(stale)
            self.counts = core.sample_counts()
        self.lst.clear()
        for s in self.steps:
            self.lst.addItem(QListWidgetItem(""))
        self._refresh_list()
        first = next((i for i, s in enumerate(self.steps) if not self.done(s[0])), 0)
        self.lst.setCurrentRow(first)
        self._start_worker()

    def _start_worker(self):
        if self.worker and self.worker.isRunning():
            return
        cfg = copy.deepcopy(self.wiz.cfg)
        self.preview.clear_image("입력을 켜는 중…")
        self.ready = False
        self.btn_start.setEnabled(False)
        self.worker = w = SessionWorker(lambda: core.RecordSession(cfg), "record")
        w.snapshot.connect(lambda s: self._snap(s) if w is self.worker else None)  # 끈 입력의 늦은 화면은 무시
        w.failed.connect(self._failed)
        w.finished.connect(lambda: self._worker_done(w))
        w.start()

    def _worker_done(self, w):
        """입력이 끊기거나 오류로 작업이 끝났을 때 (직접 끈 경우는 leave()가 정리해요)."""
        if w is not self.worker:
            return
        self.worker = None
        was = self.recording or self.count_left
        self._stop_rec_state()
        self.btn_start.setEnabled(False)
        if was:
            self.big.setText("입력이 끊겨서 녹화가 멈췄어요"); theme.set_tone(self.big, "warn")
        self.preview.clear_image("입력이 꺼졌어요. 입력을 다시 켜 주세요")

    def _stop_rec_state(self):
        """녹화·카운트다운을 멈추고 목록·버튼을 다시 쓸 수 있게 해요."""
        self.timer.stop()
        self.recording = False
        self.count_left = 0
        self.ready = False
        self.lst.setEnabled(True)
        if self.steps:
            name = self.steps[self.cur][0]
            self.btn_redo.setEnabled(self.counts.get(name, 0) > 0)
            self.btn_skip.setEnabled(True)
            self._refresh_list()

    def _failed(self, msg):
        self.preview.clear_image("입력을 열 수 없어요")
        msg = msg.split("\n\n")[0]
        if "\n" not in msg:       # 두 줄이 넘는 오류에는 무엇을 하면 되는지가 이미 적혀 있어요
            msg += "\n\n입력 방식(설정)이나 VTS 트래킹이 켜져 있는지 확인한 뒤 다시 시도해 주세요."
        QMessageBox.warning(self, "입력 오류", msg)

    def leave(self):
        self.timer.stop()
        if self.worker:
            w, self.worker = self.worker, None
            w.stop(); w.wait(5000)
        self._stop_rec_state()

    def done(self, name):
        return self.counts.get(name, 0) >= self.target(name)

    def _refresh_list(self):
        for i, (name, title, _) in enumerate(self.steps):
            n, t = self.counts.get(name, 0), self.target(name)
            if name in self.skipped:
                mark, col = "–  건너뜀", "faint"
            elif n >= t:
                mark, col = "✓  완료", "ok"
            elif n > 0:
                mark, col = f"…  {min(99, n * 100 // t)}%", "warn"
            else:
                mark, col = "○", "faint"
            it = self.lst.item(i)
            it.setText(f"{title}    {mark}")
            it.setForeground(theme.qc(col))
        self.wiz.update_nav()

    def _select(self, i):
        if i < 0 or i >= len(self.steps) or self.recording or self.count_left:
            return
        self.cur = i
        name, title, inst = self.steps[i]
        self.lbl_title.setText(title)
        self.lbl_inst.setText(inst)
        self._show_progress()
        self.big.setText("")
        self.btn_start.setEnabled(getattr(self, "ready", False))
        self.btn_skip.setEnabled(True)
        self.btn_skip.setVisible(name not in ("neutral", "talking"))
        self.btn_redo.setEnabled(self.counts.get(name, 0) > 0)

    def _show_progress(self):
        name = self.steps[self.cur][0]
        t = self.target(name)
        n = min(self.counts.get(name, 0), t)
        self.bar.setRange(0, t); self.bar.setValue(n)
        self.bar.setFormat(f"{n} / {t}  ({n * 100 // t}%)")

    # ---- 녹화
    def start_rec(self):
        if not (self.worker and self.worker.session):
            return
        name = self.steps[self.cur][0]
        self.skipped.discard(name)
        self.count_left = 3
        self.btn_start.setEnabled(False); self.btn_redo.setEnabled(False); self.btn_skip.setEnabled(False)
        self.lst.setEnabled(False)
        self.big.setText("3"); theme.set_tone(self.big, "accent")
        self.timer.start(1000)

    def _tick(self):
        self.count_left -= 1
        if self.count_left > 0:
            self.big.setText(str(self.count_left)); return
        self.timer.stop()
        name = self.steps[self.cur][0]
        base, t = self.counts.get(name, 0), self.target(name)
        self.goal = t if base < t else base + t // 2   # 이미 다 찼으면 절반만큼 더 녹화
        self.recording = True
        self.big.setText("● 녹화 중"); theme.set_tone(self.big, "rec")
        self.worker.session.start(name)

    def _recount(self, s):
        """VBridger 설정이 바뀌어 새로 시작했거나 예전 녹화를 다시 불러왔어요: 목록을 다시 세고, 까닭을 안내문 위에 보여 줘요."""
        self.counts = dict(s["counts"])
        self._refresh_list()
        first = next((i for i, st in enumerate(self.steps) if not self.done(st[0])), self.cur)
        self.lst.setCurrentRow(first)
        self._select(first)
        tone = "ok" if any(self.counts.values()) else "warn"
        self.lbl_inst.setText(f"{theme.span(s['notice'], tone, bold=True)}<br><br>{self.steps[first][2]}")
        self.recounted.emit()

    def _snap(self, s):
        if not self.ready:
            self.ready = True
            if s.get("notice"):
                self._recount(s)
            if not (self.recording or self.count_left):
                self.btn_start.setEnabled(True)
        self.counts = dict(s["counts"])
        badge = f"● REC  {self.steps[self.cur][0]}" if self.recording else ("NO FACE" if not s["face"] else "")
        self.preview.show_image(s["image"], badge, "rec" if self.recording else "faint")
        why = s.get("why") or "얼굴이 안 보여요. 화면 정면을 봐 주세요."
        self.face.setText("" if s["face"] else f"{why} (그동안은 녹화되지 않아요)")
        if self.recording:
            name = self.steps[self.cur][0]
            n = self.counts.get(name, 0)
            t = self.goal
            self.bar.setRange(0, t); self.bar.setValue(min(n, t))
            self.bar.setFormat(f"{min(n, t)} / {t}  ({min(100, n * 100 // t)}%)")
            if n >= t:
                self._finish()

    def _finish(self):
        self.recording = False
        self.worker.session.stop()
        self.big.setText("✓ 완료!"); theme.set_tone(self.big, "ok")
        self.lst.setEnabled(True)
        self._refresh_list()
        nxt = next((i for i, s in enumerate(self.steps) if not self.done(s[0]) and s[0] not in self.skipped), None)
        if nxt is not None:
            QTimer.singleShot(900, lambda: self.lst.setCurrentRow(nxt))
        else:
            self.btn_start.setEnabled(True); self.btn_redo.setEnabled(True)
            self.btn_skip.setEnabled(True)
            self.lbl_inst.setText(self.done_text)

    def redo(self):
        name = self.steps[self.cur][0]
        if QMessageBox.question(self, "다시 녹화", f"‘{name}’ 녹화를 지우고 처음부터 다시 할까요?") != QMessageBox.Yes:
            return
        if self.worker and self.worker.session:
            self.worker.command("discard", name)
        else:  # 입력이 꺼져 있으면 파일에서 바로 지워요
            core.delete_samples([name])
        self.counts[name] = 0
        self._refresh_list(); self._show_progress()
        self.btn_redo.setEnabled(False)

    def skip(self):
        name = self.steps[self.cur][0]
        self.skipped.add(name)
        self._refresh_list()
        nxt = next((i for i, s in enumerate(self.steps) if not self.done(s[0]) and s[0] not in self.skipped), None)
        if nxt is not None:
            self.lst.setCurrentRow(nxt)

    def can_next(self):
        if self.recording or self.count_left:
            return False
        base_ok = self.done("neutral") and self.done("talking")
        exprs = [s[0] for s in self.steps[2:]]
        return base_ok and all(self.done(n) or n in self.skipped for n in exprs) and any(self.done(n) for n in exprs)

# ----------------------------------------------------------------------------
class TrainPage(Page):
    title = "학습"

    def __init__(self, wiz):
        super().__init__(wiz)
        v = QVBoxLayout(self)
        self.head = big("학습하는 중이에요…"); v.addWidget(self.head)
        self.sub = para("보통 10~30초 걸려요.", "muted"); v.addWidget(self.sub)
        self.bar = QProgressBar(); self.bar.setRange(0, 0); v.addWidget(self.bar)
        self.box = QVBoxLayout(); v.addLayout(self.box)
        v.addStretch(1)
        self.ok = False
        self.task = None

    def enter(self):
        self.ok = False
        self.head.setText("학습하는 중이에요…"); self.sub.setText("보통 10~30초 걸려요."); self.bar.show()
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.deleteLater()
        cfg = copy.deepcopy(self.wiz.cfg)
        self.task = TaskWorker(lambda: core.train_model(cfg))
        self.task.done.connect(self._done)
        self.task.failed.connect(self._failed)
        self.task.finished.connect(self.wiz.update_nav)
        self.task.start()
        self.wiz.update_nav()

    def leave(self):
        if self.task and self.task.isRunning():
            self.task.wait()

    def _failed(self, msg):
        self.bar.hide()
        self.head.setText("학습하지 못했어요")
        self.sub.setText(msg.split("\n\n")[0] + "<br>[이전]으로 돌아가 녹화를 확인해 주세요.")

    def _done(self, res):
        self.bar.hide()
        self.ok = True
        rows = {r["label"]: r for r in res["rows"]}
        weak = []
        for lab in res["labels"]:
            j = judge_row(rows.get(lab))
            line = QHBoxLayout()
            lb = para(f"<span style='color:{theme.c(j['tone'])}; font-size:15px'><b>{j['icon']} {j['word']}</b></span>"
                      f" &nbsp;<b>{lab}</b> — {j['advice']}")
            line.addWidget(lb, 1)
            if j["level"] in ("fair", "weak"):
                weak.append(lab)
                b = QPushButton("더 녹화하기")
                b.clicked.connect(lambda _=False, n=lab: self.wiz.goto_record(n))
                line.addWidget(b)
            w = QWidget(); w.setLayout(line); self.box.addWidget(w)
        if weak:
            self.head.setText("학습했어요. 몇 개는 조금 더 녹화하면 좋아요")
            self.sub.setText("지금 그대로 써 봐도 되고, [더 녹화하기]로 보충한 뒤 다시 학습해도 돼요.")
        else:
            self.head.setText("학습 완료! 모든 표정이 잘 구분돼요")
            self.sub.setText("")
        self.wiz.update_nav()

    def can_next(self):
        return self.ok


# ----------------------------------------------------------------------------
class DonePage(Page):
    title = "완료"

    def __init__(self, wiz):
        super().__init__(wiz)
        v = QVBoxLayout(self)
        v.addWidget(big("준비됐어요! 🎉", 20))
        v.addWidget(para("먼저 <b>연습</b>으로 표정이 잘 잡히는지 확인해 보세요. 연습에서는 VTS 표정이 실제로 바뀌지 않고, "
                         "화면의 막대만 움직여요. 막대가 <b>빨간 선</b>을 넘으면 그 표정이 켜지는 거예요.<br>"
                         "잘 잡히면 <b>[실제로 실행하기]</b>를 누르세요. 그때부터 VTS 표정이 바뀌어요."))
        v.addSpacing(8)
        self.tips = para("", "body")
        v.addWidget(card(self.tips))
        v.addSpacing(10)
        row = QHBoxLayout()
        self.b_test = QPushButton("연습해 보기  (VTS 표정은 안 바뀌어요)"); self.b_test.setMinimumHeight(44)
        self.b_run = QPushButton("바로 실행하기"); self.b_run.setMinimumHeight(44)
        self.b_close = QPushButton("닫기"); self.b_close.setMinimumHeight(44)
        f = self.b_test.font(); f.setBold(True); self.b_test.setFont(f)
        self.b_test.setProperty("primary", True)       # 파란 강조 버튼 (gui_theme QSS)
        self.b_test.clicked.connect(lambda: wiz.finish("test"))
        self.b_run.clicked.connect(lambda: wiz.finish("run"))
        self.b_close.clicked.connect(lambda: wiz.finish(None))
        row.addWidget(self.b_test, 2); row.addWidget(self.b_run, 1); row.addWidget(self.b_close, 1)
        v.addLayout(row)
        v.addStretch(1)


# ----------------------------------------------------------------------------
def _done_enter(self):
    hk = self.wiz.cfg.get("hotkeys", {})
    lines = ["• 방송할 때마다 위쪽 <b>[▶ 시작]</b>을 누르고, <b>방송하는 동안 이 프로그램을 켜 두세요</b>. 창은 최소화해도 돼요"]
    if hk.get("enabled", True) and hk.get("pause"):
        lines.append(f"• 방송 중 갑자기 멈추고 싶으면 <b>{pretty_combo(hk['pause'])}</b> (일시정지)")
    if hk.get("enabled", True) and hk.get("release_all"):
        lines.append(f"• 자동으로 켜진 표정을 바로 끄려면 <b>{pretty_combo(hk['release_all'])}</b> (모두 끄기)")
    lines.append("• VTS에서 직접 표정 버튼을 누르면, 이 도구가 알아채고 잠시 손을 떼요")
    lines.append("• 마법사는 언제든 위쪽 <b>[처음 설정 마법사]</b> 버튼으로 다시 열 수 있어요")
    self.tips.setText("<br>".join(lines))


DonePage.enter = _done_enter


class SetupWizard(QDialog):
    def __init__(self, parent, cfg):
        super().__init__(parent)
        self.setWindowTitle("처음 설정 마법사")
        self.resize(1040, 700)
        self.cfg = copy.deepcopy(cfg)
        self.vts_info = None
        self.result_action = None
        theme.apply(self.cfg.get("ui", {}).get("theme", "system"))   # 메인 창 없이 열려도 같은 테마로
        v = QVBoxLayout(self); v.setContentsMargins(18, 14, 18, 14)
        self.steps_lbl = QLabel(); self.steps_lbl.setTextFormat(Qt.RichText); v.addWidget(self.steps_lbl)
        line = QFrame(); line.setObjectName("hline"); line.setFrameShape(QFrame.HLine); v.addWidget(line)
        self.stack = QStackedWidget(); v.addWidget(self.stack, 1)
        self.pages = [WelcomePage(self), ConnectPage(self), InputPage(self), ExprPage(self),
                      RecordPage(self), TrainPage(self), DonePage(self)]
        for p in self.pages:
            self.stack.addWidget(p)
        nav = QHBoxLayout()
        self.b_cancel = QPushButton("나중에 하기"); self.b_cancel.clicked.connect(self.reject)
        self.b_prev = QPushButton("← 이전"); self.b_prev.clicked.connect(lambda: self.go(self.idx - 1))
        self.b_next = QPushButton("다음 →"); self.b_next.setMinimumWidth(130); self.b_next.setMinimumHeight(36)
        self.b_next.setDefault(True)
        self.b_next.clicked.connect(self.next)
        nav.addWidget(self.b_cancel); nav.addStretch(1); nav.addWidget(self.b_prev); nav.addWidget(self.b_next)
        v.addLayout(nav)
        self.idx = 0
        self.go(0)

    def save_cfg(self):
        core.save_config(self.cfg)

    def go(self, i):
        if i < 0 or i >= len(self.pages):
            return
        if 0 <= self.idx < len(self.pages) and self.stack.currentWidget() is self.pages[self.idx]:
            self.pages[self.idx].leave()
        self.idx = i
        self.stack.setCurrentIndex(i)
        self.pages[i].enter()
        self.update_nav()

    def next(self):
        p = self.pages[self.idx]
        if p.can_next() and p.on_next():
            self.go(self.idx + 1)

    def goto_record(self, label):
        self.go(self.pages.index(next(p for p in self.pages if isinstance(p, RecordPage))))
        rp = self.pages[self.idx]
        i = next((k for k, s in enumerate(rp.steps) if s[0] == label), 0)
        rp.lst.setCurrentRow(i)

    def update_nav(self):
        labels = [p.title for p in self.pages[1:-1]]
        cur = self.idx - 1
        parts = []
        for k, t in enumerate(labels):
            if k < cur:
                parts.append(theme.span(f"✓ {t}", "ok"))
            elif k == cur:
                parts.append(theme.span(f"● {t}", "accent", bold=True))
            else:
                parts.append(theme.span(f"○ {t}", "faint"))
        self.steps_lbl.setText("&nbsp;&nbsp;›&nbsp;&nbsp;".join(parts))
        last = self.idx == len(self.pages) - 1
        self.b_prev.setVisible(0 < self.idx and not last)
        self.b_next.setVisible(not last)
        self.b_cancel.setVisible(not last)
        p = self.pages[self.idx]
        self.b_next.setEnabled(p.can_next())
        self.b_next.setText("시작하기 →" if self.idx == 0 else ("학습하기 →" if isinstance(p, RecordPage) else "다음 →"))

    def finish(self, action):
        self.result_action = action
        self.cfg["setup_done"] = True
        self.save_cfg()
        self.accept()

    def reject(self):
        for p in self.pages:
            p.leave()
        super().reject()

    def closeEvent(self, e):
        for p in self.pages:
            p.leave()
        super().closeEvent(e)
