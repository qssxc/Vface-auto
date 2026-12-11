"""표정·움직임 설정 화면: config의 labels / motions 를 쉬운 말로 편집해요."""
import copy
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSlider, QTableWidget, QVBoxLayout, QWidget,
)

import vts_core as core

FIXED = ("neutral", "talking")
NONE_ACTION = ("none", "")
MULTI = ("multi", "")


def enc(t):
    return f"{t[0]}|{t[1]}"


def dec(s):
    a, _, b = s.partition("|")
    return (a, b)


def para(text, color="#555"):
    l = QLabel(text); l.setWordWrap(True); l.setTextFormat(Qt.RichText); l.setStyleSheet(f"color:{color};")
    return l


def as_list(a):
    return a if isinstance(a, list) else ([a] if a else [])


# ----------------------------------------------------------------------------
# 표정 목록
# ----------------------------------------------------------------------------
class LabelTable(QWidget):
    changed = Signal()
    COLS = ["이름", "이 표정을 지으면 켤 것", "말하면서도 켜기", "다른 표정과 동시에",
            "켜짐 기준", "꺼짐 기준", "다시 켜기까지(초)", "녹화", ""]
    TRIG = {"on_threshold": 4, "off_threshold": 5, "cooldown_sec": 6}   # 표정마다 따로 정하는 값 → 열 번호

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)
        self.tbl = QTableWidget(0, len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch); h.setSectionResizeMode(1, QHeaderView.Stretch)
        for c in range(2, len(self.COLS)):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        tips = {4: "표정 확률이 이 값을 넘으면 켜져요. 높을수록 확실할 때만 켜져요.",
                5: "켜진 뒤 확률이 이 값 아래로 내려가면 꺼져요. 켜짐 기준보다 낮아야 해요.",
                6: "꺼진 뒤 이 시간 동안은 다시 켜지지 않아요. 자꾸 깜빡이면 늘려 보세요."}
        for c, t in tips.items():
            self.tbl.horizontalHeaderItem(c).setToolTip(t)
        self.tbl.verticalHeader().hide()
        self.tbl.setSelectionMode(QTableWidget.NoSelection)
        v.addWidget(self.tbl)
        self.rows = []      # [{orig, name, combo, talk, solo, count_lbl}]
        self.choices = []   # [(text, (type, value))]
        self.loaded = False  # VTS 목록을 불러왔는지
        self.defaults = {"on_threshold": 0.75, "off_threshold": 0.45, "cooldown_sec": 0.0}  # 공통값 (새 표정에 써요)

    def set_choices(self, expressions, hotkeys, loaded=True):
        self.loaded = loaded
        ch = [("(켜지 않음 · 꼬리·귀 움직임에만 사용)", NONE_ACTION)]
        ch += [(f"표정: {f}", ("expression", f)) for f in expressions]
        ch += [(f"핫키: {h}", ("hotkey", h)) for h in hotkeys]
        self.choices = ch
        for r in self.rows:
            self._fill_combo(r["combo"], self._current(r))

    def _fill_combo(self, combo, cur):
        combo.blockSignals(True)
        combo.clear()
        items = list(self.choices)
        if cur not in [c[1] for c in items]:  # VTS 목록에 없는 기존 값도 보이게
            label = {"expression": "표정", "hotkey": "핫키"}.get(cur[0])
            suffix = "  (지금 VTS 모델에 없음)" if self.loaded else ""
            items.append((f"{label}: {cur[1]}{suffix}" if label else "여러 개 (고급 편집에서)", cur))
        for text, data in items:
            combo.addItem(text, enc(data))
        combo.setCurrentIndex(max(0, [d for _, d in items].index(cur)))
        combo.blockSignals(False)

    @staticmethod
    def action_key(label):
        acts = as_list(label.get("action"))
        if not acts:
            return NONE_ACTION
        if len(acts) > 1:
            return MULTI
        a = acts[0]
        return (a["type"], a.get("file") if a["type"] == "expression" else (a.get("name") or a.get("id")))

    def _current(self, r):
        d = r["combo"].currentData()
        return dec(d) if d else self.action_key(r["orig"])

    def load(self, labels, counts):
        self.tbl.setRowCount(0)
        self.rows = []
        known = set()
        for l in labels:
            k = self.action_key(l)
            if k[0] == "expression":
                known.add(k)
        for l in labels:
            if l["name"] in FIXED:
                continue
            self.add_row(l, counts.get(l["name"], 0))

    def add_row(self, label=None, count=0):
        label = copy.deepcopy(label or {"name": "", "group": "face"})
        r = self.tbl.rowCount(); self.tbl.insertRow(r)
        name = QLineEdit(label.get("name", "")); name.setPlaceholderText("예: 웃음, XD, 놀람")
        combo = QComboBox()
        talk = QCheckBox(); talk.setChecked(bool(label.get("allow_talking")))
        talk.setToolTip("웃음처럼 말하면서도 짓는 표정이면 체크. 입 모양이 핵심인 표정(입 벌리기·삐죽)은 끄세요.")
        solo = QCheckBox(); solo.setChecked(label.get("group", "face") != "face")
        solo.setToolTip("체크하면 다른 표정이 켜져 있어도 같이 켜져요 (예: 귀·꼬리 동작). "
                        "체크하지 않은 표정끼리는 한 번에 하나만 켜져요.")
        cnt = QLabel(f"{count}"); cnt.setAlignment(Qt.AlignCenter)
        cnt.setStyleSheet("color:#2e9e5b;" if count >= 150 else "color:#d98a00;")
        cnt.setToolTip("녹화된 프레임 수. 150개 이상 권장 (약 5초)")
        rm = QPushButton("삭제")
        spins = {}
        for k in self.TRIG:
            sp = QDoubleSpinBox()
            if k == "cooldown_sec":
                sp.setRange(0, 120); sp.setSingleStep(0.5); sp.setDecimals(1)
            else:
                sp.setRange(0.05, 1.0); sp.setSingleStep(0.05); sp.setDecimals(2)
            sp.setValue(float(label.get(k, self.defaults[k])))
            spins[k] = sp
        row = {"orig": label, "name": name, "combo": combo, "talk": talk, "solo": solo, "count": cnt, "spins": spins}
        self.rows.append(row)
        self._fill_combo(combo, self.action_key(label))
        self.tbl.setCellWidget(r, 0, name); self.tbl.setCellWidget(r, 1, combo)
        for c, w in ((2, talk), (3, solo)):
            box = QWidget(); hl = QHBoxLayout(box); hl.addWidget(w); hl.setAlignment(Qt.AlignCenter); hl.setContentsMargins(0, 0, 0, 0)
            self.tbl.setCellWidget(r, c, box)
        for k, c in self.TRIG.items():
            self.tbl.setCellWidget(r, c, spins[k])
        self.tbl.setCellWidget(r, 7, cnt); self.tbl.setCellWidget(r, 8, rm)
        self.tbl.setRowHeight(r, 34)
        rm.clicked.connect(lambda: self.remove_row(row))
        combo.currentIndexChanged.connect(lambda *_: self._trig_enabled(row))
        self._trig_enabled(row)
        for sig in (name.textChanged, combo.currentIndexChanged, talk.toggled, solo.toggled) + \
                tuple(sp.valueChanged for sp in spins.values()):
            sig.connect(lambda *_: self.changed.emit())
        self.changed.emit()
        return row

    def _trig_enabled(self, row):
        """켤 것이 없는 표정(꼬리·귀 움직임에만 쓰는 표정)은 기준 값을 쓰지 않아요."""
        on = self._current(row)[0] != "none"
        for sp in row["spins"].values():
            sp.setEnabled(on)

    def remove_row(self, row):
        i = self.rows.index(row)
        self.rows.pop(i); self.tbl.removeRow(i)
        self.changed.emit()

    def names(self):
        return [r["name"].text().strip() for r in self.rows if r["name"].text().strip()]

    def build(self):
        """→ (labels 목록, 오류 문구 or None)"""
        names = [r["name"].text().strip() for r in self.rows]
        if any(not n for n in names):
            return None, "이름이 비어 있는 표정이 있어요."
        if len(set(names)) != len(names):
            return None, "같은 이름이 두 번 쓰였어요."
        if any(n.lower() in ("neutral", "talking", "other") for n in names):
            return None, "neutral, talking, other는 쓸 수 없는 이름이에요."
        out = []
        for r, n in zip(self.rows, names):
            l = copy.deepcopy(r["orig"])
            old_name = l.get("name")
            l["name"] = n
            kind, val = self._current(r)
            old_key = self.action_key(r["orig"])
            if (kind, val) != old_key and kind != "multi":
                if kind == "none":
                    l.pop("action", None)
                elif kind == "expression":
                    l["action"] = {"type": "expression", "file": val}
                else:
                    l["action"] = {"type": "hotkey", "name": val, "toggle_off": True}
            if kind == "none":
                for k in self.TRIG:
                    l.pop(k, None)
            else:
                vals = {k: round(r["spins"][k].value(), 3) for k in self.TRIG}
                if vals["off_threshold"] >= vals["on_threshold"]:
                    return None, f"'{n}': 꺼짐 기준은 켜짐 기준보다 낮아야 해요."
                l.update(vals)
            if r["talk"].isChecked():
                l["allow_talking"] = True
            else:
                l.pop("allow_talking", None)
            orig_group = r["orig"].get("group", "face")
            if r["solo"].isChecked():
                l["group"] = orig_group if orig_group != "face" else n   # 자기만의 그룹 → 다른 표정과 동시에 켜질 수 있음
            else:
                l["group"] = "face"
            out.append(l)
        return out, None


# ----------------------------------------------------------------------------
# 꼬리·귀 움직임
# ----------------------------------------------------------------------------
TEMPLATES = {
    "tail_wag": ("꼬리 흔들기", {"param": "AutoTailWag", "type": "wag", "amplitude": [0, 30], "speed_hz": [1.2, 3.5],
                                 "attack": 0.2, "release": 1.0,
                                 "idle": {"every": [6, 15], "duration": 1.5, "amplitude": 8, "speed_hz": 1.5}}),
    "ear_droop": ("귀 처지기", {"param": "AutoEarDroop", "type": "level", "range": [0, -20], "attack": 0.4, "release": 1.2}),
    "ear_perk": ("귀 쫑긋", {"param": "AutoEarPerk", "type": "level", "range": [0, 15], "attack": 0.1, "release": 0.6}),
    "custom_wag": ("직접 만들기: 흔들기", {"param": "AutoWag", "type": "wag", "amplitude": [0, 20], "speed_hz": [1.0, 3.0],
                                       "attack": 0.2, "release": 1.0}),
    "custom_level": ("직접 만들기: 올리고 내리기", {"param": "AutoLevel", "type": "level", "range": [0, 20],
                                              "attack": 0.3, "release": 1.0}),
}
SPEEDS = [(0.6, 1.8), (0.9, 2.6), (1.2, 3.5), (1.6, 4.3), (2.0, 5.0)]   # 느림 … 빠름
SMOOTH = [(0.05, 0.3), (0.12, 0.6), (0.2, 1.0), (0.35, 1.6), (0.5, 2.4)]  # 즉각 … 부드럽게


def nearest(options, value):
    return min(range(len(options)), key=lambda i: sum(abs(a - b) for a, b in zip(options[i], value)))


class MotionCard(QFrame):
    removed = Signal(object)
    changed = Signal()

    def __init__(self, motion, driver_choices):
        super().__init__()
        self.m = copy.deepcopy(motion)
        self.setObjectName("mcard")
        self.setStyleSheet("QFrame#mcard { background:#f7f8fb; border:1px solid #e1e3ea; border-radius:10px; }")
        v = QVBoxLayout(self); v.setContentsMargins(12, 8, 12, 8); v.setSpacing(4)
        head = QHBoxLayout()
        self.title = QLabel(); f = self.title.font(); f.setBold(True); f.setPointSize(11); self.title.setFont(f)
        head.addWidget(self.title); head.addStretch(1)
        rm = QPushButton("삭제"); rm.clicked.connect(lambda: self.removed.emit(self)); head.addWidget(rm)
        v.addLayout(head)
        from PySide6.QtWidgets import QGridLayout
        g = QGridLayout(); g.setHorizontalSpacing(14); g.setVerticalSpacing(6); v.addLayout(g)
        wag = self.m["type"] == "wag"

        def lab(t):
            l = QLabel(t); l.setStyleSheet("color:#444;"); return l
        self.driver = QComboBox()
        self.param = QLineEdit(); self.param.setMaxLength(32)
        pr = QHBoxLayout(); pr.addWidget(self.param, 1)
        cp = QPushButton("복사"); cp.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.param.text()))
        pr.addWidget(cp)
        self.strength = QSlider(Qt.Horizontal); self.strength.setRange(2, 60)
        self.str_lbl = QLabel(); self.str_lbl.setMinimumWidth(24)
        sr = QHBoxLayout(); sr.addWidget(self.strength, 1); sr.addWidget(self.str_lbl)
        self.direction = QComboBox(); self.direction.addItems(["올라가게 (+)", "내려가게 (−)"])
        self.speed = QSlider(Qt.Horizontal); self.speed.setRange(0, 4)
        sp = QHBoxLayout(); sp.addWidget(QLabel("느리게")); sp.addWidget(self.speed, 1); sp.addWidget(QLabel("빠르게"))
        self.smooth = QSlider(Qt.Horizontal); self.smooth.setRange(0, 4)
        sm = QHBoxLayout(); sm.addWidget(QLabel("즉각")); sm.addWidget(self.smooth, 1); sm.addWidget(QLabel("부드럽게"))
        self.idle = QCheckBox("감정이 없을 때도 가끔 살랑살랑")
        g.addWidget(lab("반응할 표정"), 0, 0); g.addWidget(self.driver, 0, 1)
        g.addWidget(lab("VTS 파라미터 이름"), 0, 2); g.addLayout(pr, 0, 3)
        g.addWidget(lab("최대 세기" if wag else "움직이는 정도"), 1, 0); g.addLayout(sr, 1, 1)
        if wag:
            g.addWidget(lab("흔드는 속도"), 1, 2); g.addLayout(sp, 1, 3)
        else:
            g.addWidget(lab("방향"), 1, 2); g.addWidget(self.direction, 1, 3)
        g.addWidget(lab("반응"), 2, 0); g.addLayout(sm, 2, 1)
        if wag:
            g.addWidget(self.idle, 2, 2, 1, 2)
        g.setColumnStretch(1, 1); g.setColumnStretch(3, 1)
        self.hint = para("", "#777"); v.addWidget(self.hint)
        # 값 채우기
        self.set_drivers(driver_choices)
        if wag:
            amp = self.m.get("amplitude", [0, 30])
            self.strength.setValue(int(max(abs(amp[0]), abs(amp[1]))))
            self.speed.setValue(nearest(SPEEDS, self.m.get("speed_hz", [1.2, 3.5])))
            self.idle.setChecked(bool(self.m.get("idle")))
        else:
            r = self.m.get("range", [0, 20])
            self.strength.setValue(int(abs(r[1] - r[0])) or 20)
            self.direction.setCurrentIndex(1 if r[1] < r[0] else 0)
        self.smooth.setValue(nearest(SMOOTH, (self.m.get("attack", 0.2), self.m.get("release", 1.0))))
        self.param.setText(self.m.get("param", ""))
        self.init = {"driver": self.driver.currentData(), "strength": self.strength.value(), "speed": self.speed.value(), "smooth": self.smooth.value(),
                     "idle": self.idle.isChecked(), "dir": self.direction.currentIndex()}
        for w in (self.strength.valueChanged, self.speed.valueChanged, self.smooth.valueChanged, self.idle.toggled,
                  self.param.textChanged, self.driver.currentIndexChanged, self.direction.currentIndexChanged):
            w.connect(self._update)
        self._update()

    def set_drivers(self, choices):
        drivers = core.motion_drivers(self.m)
        cur = drivers[0] if len(drivers) == 1 else ("__multi__" if drivers else "")
        self.driver.blockSignals(True)
        self.driver.clear()
        items = list(choices)
        if cur and cur not in [d for _, d in items]:
            items.append(("여러 입력 (고급 편집에서)" if cur == "__multi__" else f"{cur}  (지금 목록에 없음)", cur))
        if not cur:
            items.insert(0, ("(골라 주세요)", ""))
        for t, d in items:
            self.driver.addItem(t, d)
        self.driver.setCurrentIndex(max(0, [d for _, d in items].index(cur)))
        self.driver.blockSignals(False)

    def _update(self, *_):
        wag = self.m["type"] == "wag"
        kind = {"wag": "흔들기", "level": "올리고 내리기"}[self.m["type"]]
        drv = self.driver.currentText().split("  (")[0]
        self.title.setText(f"{self.param.text() or '(이름 없음)'}  ·  {kind}")
        self.str_lbl.setText(f"{self.strength.value()}")
        ok = bool(core.PARAM_NAME_RE.match(self.param.text()))
        self.param.setStyleSheet("" if ok else "background:#fde7e5;")
        what = ("세게 흔들수록" if wag else "많이 움직일수록")
        self.hint.setText(
            (f"<b>{drv}</b> 표정이 강할수록 {what} 커져요. " if self.driver.currentData() else "")
            + f"VTS 모델 설정에서 새 파라미터를 추가해 <b>입력 = {self.param.text() or '?'}</b>, "
              "<b>출력 = 모델의 꼬리/귀 파라미터</b>로 연결하세요."
            + ("" if ok else "<br><span style='color:#d33'>파라미터 이름은 영문·숫자만 4~32자여야 해요.</span>"))
        self.changed.emit()

    def build(self):
        """화면에서 바꾼 항목만 반영하고, 건드리지 않은 값(세밀한 숫자)은 그대로 둬요."""
        m = copy.deepcopy(self.m)
        m["param"] = self.param.text().strip()
        d = self.driver.currentData()
        if d and d != "__multi__":
            if d != self.init.get("driver"):
                m.pop("input", None)        # 입력을 바꾸면 이전 입력에 맞춘 범위는 버려요
            m["driven_by"] = d
        s, i = self.strength.value(), self.init
        if m["type"] == "wag":
            if s != i["strength"]:
                m["amplitude"] = [0, s]
            if self.speed.value() != i["speed"]:
                m["speed_hz"] = list(SPEEDS[self.speed.value()])
            if self.idle.isChecked() != i["idle"]:
                if self.idle.isChecked():
                    m["idle"] = {"every": [6, 15], "duration": 1.5, "amplitude": max(3, s // 4), "speed_hz": 1.5}
                else:
                    m.pop("idle", None)
        else:
            if s != i["strength"] or self.direction.currentIndex() != i["dir"]:
                m["range"] = [0, -s if self.direction.currentIndex() == 1 else s]
        if self.smooth.value() != i["smooth"]:
            m["attack"], m["release"] = SMOOTH[self.smooth.value()]
        return m

    def error(self):
        if not core.PARAM_NAME_RE.match(self.param.text()):
            return f"'{self.param.text()}': 파라미터 이름은 영문·숫자만 4~32자여야 해요."
        if not self.driver.currentData():
            return f"'{self.param.text()}': 반응할 표정을 골라 주세요."
        return None


class MotionList(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)
        add = QHBoxLayout()
        add.addWidget(QLabel("추가:"))
        for key, (t, _) in TEMPLATES.items():
            b = QPushButton("+ " + t)
            b.clicked.connect(lambda _=False, k=key: self.add_template(k))
            add.addWidget(b)
        add.addStretch(1)
        v.addLayout(add)
        self.area = QScrollArea(); self.area.setWidgetResizable(True); self.area.setFrameShape(QFrame.NoFrame)
        inner = QWidget(); self.box = QVBoxLayout(inner); self.box.addStretch(1)
        self.area.setWidget(inner)
        v.addWidget(self.area, 1)
        self.cards = []
        self.driver_choices = []

    def set_driver_choices(self, label_names, inputs):
        ch = [(f"표정: {n}", n) for n in label_names]
        ch += [(f"얼굴 값: {i}", f"in:{i}") for i in inputs]
        self.driver_choices = ch
        for c in self.cards:
            c.set_drivers(ch)
            c._update()

    def load(self, motions):
        for c in list(self.cards):
            self._remove(c, ask=False)
        for m in motions:
            self._add(m)

    def _add(self, m):
        c = MotionCard(m, self.driver_choices)
        c.removed.connect(lambda card: self._remove(card))
        c.changed.connect(self.changed.emit)
        self.cards.append(c)
        self.box.insertWidget(self.box.count() - 1, c)
        self.changed.emit()
        return c

    def add_template(self, key):
        m = copy.deepcopy(TEMPLATES[key][1])
        labels = [d for _, d in self.driver_choices if not d.startswith("in:")]
        if labels:
            m["driven_by"] = labels[0]
        used = {c.param.text() for c in self.cards}
        base, i = m["param"], 2
        while m["param"] in used:
            m["param"] = f"{base}{i}"; i += 1
        c = self._add(m)
        self.area.ensureWidgetVisible(c)

    def _remove(self, card, ask=True):
        if ask and QMessageBox.question(self, "삭제", f"'{card.param.text()}' 움직임을 지울까요?") != QMessageBox.Yes:
            return
        self.cards.remove(card)
        card.setParent(None); card.deleteLater()
        self.changed.emit()

    def build(self):
        errs = [e for e in (c.error() for c in self.cards) if e]
        params = [c.param.text() for c in self.cards]
        types = {}
        for c in self.cards:
            types.setdefault(c.param.text(), set()).add(c.m["type"])
        if errs:
            return None, errs[0]
        return [c.build() for c in self.cards], None


# ----------------------------------------------------------------------------
# 탭 전체
# ----------------------------------------------------------------------------
class ExpressionEditor(QWidget):
    """메인 창의 '표정·움직임' 탭."""
    saved = Signal(object)          # 저장된 cfg
    want_vts = Signal()             # VTS 목록 불러오기 요청
    want_train = Signal()

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(para("자동으로 켤 표정과 꼬리·귀 움직임을 정해요. 바꾼 뒤 <b>[저장]</b>을 누르세요. "
                           "새 표정은 [녹화] 탭이나 마법사에서 녹화한 뒤 학습해야 동작해요."), 1)
        self.b_vts = QPushButton("VTS에서 표정 목록 불러오기"); self.b_vts.clicked.connect(self.want_vts.emit)
        top.addWidget(self.b_vts)
        v.addLayout(top)
        self.vts_state = para("", "#888"); v.addWidget(self.vts_state)
        g1 = QGroupBox("표정"); l1 = QVBoxLayout(g1)
        self.labels = LabelTable(); l1.addWidget(self.labels)
        r = QHBoxLayout()
        b = QPushButton("+ 표정 추가"); b.clicked.connect(lambda: self.labels.add_row()); r.addWidget(b)
        r.addWidget(para("<b>다른 표정과 동시에</b>: 체크하지 않은 표정끼리는 한 번에 하나만 켜져요. "
                         "귀·꼬리 동작처럼 얼굴 표정과 함께 켜져도 되는 것만 체크하세요.<br>"
                         "<b>켜짐·꺼짐 기준, 다시 켜기까지</b>: 표정마다 따로 정해요. 새 표정은 [설정] 탭의 공통값으로 시작해요. "
                         "너무 자주 켜지면 켜짐 기준을 올리고, 꺼졌다 바로 다시 켜지면 '다시 켜기까지'를 늘려 보세요.", "#777"), 1)
        l1.addLayout(r)
        v.addWidget(g1, 2)
        g2 = QGroupBox("꼬리·귀 움직임  (켜고 끄기가 아니라, 표정 세기에 따라 계속 움직여요)"); l2 = QVBoxLayout(g2)
        self.motions = MotionList(); l2.addWidget(self.motions)
        v.addWidget(g2, 5)
        bot = QHBoxLayout()
        self.status = para("", "#666"); bot.addWidget(self.status, 1)
        self.b_revert = QPushButton("되돌리기"); self.b_revert.clicked.connect(lambda: self.load(self.cfg))
        self.b_save = QPushButton("저장"); self.b_save.setMinimumHeight(36); self.b_save.setMinimumWidth(140)
        self.b_save.clicked.connect(self.save)
        bot.addWidget(self.b_revert); bot.addWidget(self.b_save)
        v.addLayout(bot)
        self.cfg = None
        self.vts_info = None
        self.dirty = False
        self.labels.changed.connect(self._changed)
        self.motions.changed.connect(self._mark)

    def _mark(self):
        if self.cfg is not None and not self._loading:
            self.dirty = True
            self.status.setText("<span style='color:#d98a00'>저장하지 않은 변경이 있어요.</span>")

    def _changed(self):
        self.motions.set_driver_choices(self.labels.names(), self._input_names(self.vts_info or {}))
        self._mark()

    _loading = False

    @staticmethod
    def _input_names(info):
        if core.SOURCE == "vbridger":
            return info.get("vbridger_inputs", [])
        if core.SOURCE == "vts":
            return info.get("inputs", [])
        return core.BLENDSHAPE_NAMES

    def load(self, cfg, counts=None):
        self._loading = True
        self.cfg = copy.deepcopy(cfg)
        info = self.vts_info or {}
        ex = [e["file"] for e in info.get("expressions", [])]
        hk = [h["name"] for h in info.get("hotkeys", [])]
        self.labels.set_choices(ex, hk, loaded=bool(info))
        det = self.cfg.get("detection", {})
        self.labels.defaults = {k: float(det.get(k, v)) for k, v in self.labels.defaults.items()}
        self.labels.load(self.cfg["labels"], counts if counts is not None else core.sample_counts())
        self.motions.set_driver_choices(self.labels.names(), self._input_names(info))
        motions, notes = core.adapt_motions(self.cfg.get("motions", []), core.SOURCE,
                                            self._input_names(info) or None)
        self.motions.load(motions)
        self._loading = False
        self.dirty = bool(notes)
        self.status.setText("<span style='color:#d98a00'>웹캠 전용 값을 지금 입력의 값으로 바꿨어요. "
                            "[저장]을 누르면 반영돼요.</span><br>" + "<br>".join(notes) if notes else "")
        self.vts_state.setText(f"VTS 모델 <b>{info.get('model', '')}</b>의 표정 {len(ex)}개, 핫키 {len(hk)}개를 불러왔어요." if info else
                               "VTS 표정 목록을 아직 불러오지 않았어요. 위 버튼으로 불러오면 드롭다운에서 고를 수 있어요.")

    def set_vts_info(self, info):
        self.vts_info = info
        if self.cfg:
            dirty = self.dirty
            labels, _ = self.labels.build()
            motions, _ = self.motions.build()
            cfg = copy.deepcopy(self.cfg)
            if labels is not None:
                cfg["labels"] = [l for l in cfg["labels"] if l["name"] in FIXED] + labels
            if motions is not None:
                cfg["motions"] = motions
            keep = self.cfg
            self.load(cfg)
            self.cfg = keep
            if dirty:
                self._mark()

    def save(self):
        labels, err = self.labels.build()
        if err:
            QMessageBox.warning(self, "확인해 주세요", err); return False
        motions, err = self.motions.build()
        if err:
            QMessageBox.warning(self, "확인해 주세요", err); return False
        cfg = copy.deepcopy(self.cfg)
        fixed = [l for l in cfg["labels"] if l["name"] in FIXED]
        for n in FIXED:
            if n not in [l["name"] for l in fixed]:
                fixed.append({"key": "", "name": n})
        new = fixed + labels
        used = set()
        for l in new:  # 키 다시 매기기 (기존 키는 가능하면 유지)
            k = str(l.get("key", ""))
            if not k or k in used or k in "mpqs":
                k = next(c for c in "0123456789abcdefghijklnortuvwxyz" if c not in used)
            l["key"] = k; used.add(k)
        renamed = {r["orig"].get("name"): r["name"].text().strip() for r in self.labels.rows
                   if r["orig"].get("name") and r["orig"]["name"] != r["name"].text().strip()}
        for m in motions:  # 표정 이름을 바꿨으면 움직임의 입력도 새 이름으로
            d = m.get("driven_by")
            if isinstance(d, str) and d in renamed:
                m["driven_by"] = renamed[d]
            elif isinstance(d, list):
                m["driven_by"] = [renamed.get(x, x) for x in d]
        cfg["labels"] = new
        cfg["motions"] = motions
        try:
            core.fill_defaults(cfg)
            core.validate_motions(cfg)
        except core.AppError as e:
            QMessageBox.warning(self, "확인해 주세요", str(e)); return False
        old_det = set(core.detected_labels(self.cfg))
        new_det = set(core.detected_labels(cfg))
        if renamed:
            for old, newn in renamed.items():
                core.rename_samples(old, newn)
        core.save_config(cfg)
        self.cfg = copy.deepcopy(cfg)
        self.dirty = False
        counts = core.sample_counts()
        need_rec = sorted(n for n in new_det if counts.get(n, 0) < 150)
        msg = ["저장했어요."]
        if need_rec:
            msg.append(f"녹화가 부족한 표정: <b>{', '.join(need_rec)}</b> → [녹화] 탭에서 녹화하세요.")
        retrain = new_det != old_det or bool(renamed) or self._model_labels() != new_det
        if retrain and not need_rec:
            msg.append("표정 구성이 바뀌어서 <b>다시 학습</b>해야 해요.")
        self.status.setText("<br>".join(msg))
        self.load(cfg)
        self.status.setText("<br>".join(msg))
        self.saved.emit(cfg)
        if retrain and not need_rec and QMessageBox.question(self, "저장했어요", "표정 구성이 바뀌었어요. 지금 다시 학습할까요?") == QMessageBox.Yes:
            self.want_train.emit()
        return True

    @staticmethod
    def _model_labels():
        try:
            return set(core.load_model()["detectors"].labels)
        except Exception:
            return set()
