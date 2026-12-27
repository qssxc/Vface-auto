"""트래킹 값으로 그리는 얼굴 스켈레톤 (VTS·VBridger 입력의 미리보기·썸네일).

캐릭터 그림이 아니라 '값이 어떻게 들어오는지' 보는 그림이에요.
선(윤곽·눈·눈썹·입)과 점(눈동자·눈썹 끝·입꼬리)만 그려요.
색은 GUI가 테마에 맞춰 set_colors로 넣어 줘요 (CLI는 기본 색).
"""
import math

# 얼굴 그림에 쓰는 VTS 기본 입력 이름 (VBridger도 이 이름의 값은 VTS 기본 입력에 넣어 줘요)
GLYPH_KEYS = {"FaceAngleX", "FaceAngleY", "FaceAngleZ", "CheekPuff", "Brows", "EyeOpenLeft", "EyeOpenRight",
              "BrowLeftY", "BrowRightY", "EyeLeftX", "EyeLeftY", "EyeRightX", "EyeRightY", "MouthOpen",
              "MouthSmile", "MouthX", "TongueOut"}

BASE = (320, 240)       # 이 크기를 기준으로 그리고, 다른 크기는 비율대로 늘리거나 줄여요

# BGR (OpenCV 순서). bg = 배경, line = 선, point = 움직이는 점, dim = 얼굴이 안 보일 때
COLORS = {"bg": (34, 30, 30), "line": (222, 214, 206), "point": (66, 186, 247), "dim": (110, 104, 100)}


def _bgr(col):
    """'#rrggbb' 또는 (b, g, r) → (b, g, r)"""
    if isinstance(col, str):
        s = col.lstrip("#")
        return (int(s[4:6], 16), int(s[2:4], 16), int(s[0:2], 16))
    return tuple(int(x) for x in col)


def set_colors(bg=None, line=None, point=None, dim=None):
    """그림 색을 바꿔요 (GUI 테마가 바뀔 때 불러요). '#rrggbb' 또는 BGR 튜플."""
    for k, v in (("bg", bg), ("line", line), ("point", point), ("dim", dim)):
        if v is not None:
            COLORS[k] = _bgr(v)


def _clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def face_shapes(v):
    """값 → 그릴 모양 (기준 크기 320×240, 얼굴 가운데가 (0, 0)인 좌표).

    돌려주는 것: {"outline": 점들, "lines": [(점들, 닫힘)], "points": [점], "rings": [(점, 반지름)]}
    테스트가 모양을 숫자로 확인할 수 있게 그리기와 나눴어요.
    """
    g = lambda k, d=0.0: float(v.get(k, d))
    yaw = _clip(g("FaceAngleX"), -45, 45)
    # 고개를 돌리면 눈·코·입이 윤곽보다 조금 더 그쪽으로 가요 (입체감)
    fx = -yaw * 0.6
    lines, points, rings = [], [], []

    outline = [(78 * math.cos(math.radians(a)), 92 * math.sin(math.radians(a))) for a in range(0, 360, 12)]

    brows = g("Brows", 0.5)
    for sx, eo, by, ex_k, ey_k in ((-1, g("EyeOpenLeft", 1), g("BrowLeftY", brows), "EyeLeftX", "EyeLeftY"),
                                   (1, g("EyeOpenRight", 1), g("BrowRightY", brows), "EyeRightX", "EyeRightY")):
        ex, ey = fx + sx * 30, -18.0
        eo = _clip(eo, 0.0, 1.3)
        if eo < 0.15:
            # 감은 눈: 아래로 둥근 선 (‿)
            lines.append(([(ex + 13 * math.cos(math.radians(a)), ey + 4 * math.sin(math.radians(a)))
                           for a in range(0, 181, 15)], False))
        else:
            up, lo = 10 * eo, 6 * eo
            top = [(ex + 13 * math.cos(math.radians(a)), ey - up * math.sin(math.radians(a))) for a in range(0, 181, 15)]
            bot = [(ex - 13 * math.cos(math.radians(a)), ey + lo * math.sin(math.radians(a))) for a in range(0, 181, 15)]
            lines.append((top + bot, True))
            px = ex + _clip(g(ex_k), -1, 1) * 7
            py = ey - _clip(g(ey_k), -1, 1) * min(up, 5)
            points.append((px, py))
        # 눈썹: 올리면 위로, 내리면(찌푸리면) 안쪽 끝이 더 내려가요
        by = _clip(by, 0.0, 1.0)
        base = ey - 22 - (by - 0.5) * 20
        inner = (ex - sx * 14, base + (0.5 - by) * 10)
        outer = (ex + sx * 14, base - (0.5 - by) * 3)
        lines.append(([inner, outer], False))
        points += [inner, outer]

    # 코 (고개 방향이 잘 보이게)
    nx = fx * 1.2
    lines.append(([(nx, 2), (nx - 4, 14), (nx + 2, 16)], False))

    mo = _clip(g("MouthOpen"), 0.0, 1.0)
    sm = _clip(g("MouthSmile", 0.5), 0.0, 1.0)
    mx, my = fx + _clip(g("MouthX"), -1, 1) * 10, 44.0
    c = (sm - 0.5) * 24         # + 웃음(입꼬리 위) / - 시무룩(입꼬리 아래)
    ts = [i / 8 - 1 for i in range(17)]
    upper = [(mx + 26 * t, my - c / 2 + c * 1.5 * (1 - t * t) - mo * 6 * (1 - t * t)) for t in ts]
    if mo > 0.08:
        lower = [(mx + 26 * t, my - c / 2 + c * 1.5 * (1 - t * t) + mo * 24 * (1 - t * t)) for t in ts]
        lines.append((upper + lower[::-1][1:-1], True))
    else:
        lines.append((upper, False))
    points += [upper[0], upper[-1]]

    tongue = _clip(g("TongueOut"), 0.0, 1.0)
    if tongue > 0.3:
        ty = my + c * 1.5 + max(mo * 24, 4) - 2
        lines.append(([(mx + 9 * math.cos(math.radians(a)), ty + 9 * tongue * math.sin(math.radians(a)))
                       for a in range(0, 181, 15)], False))

    cheek = _clip(g("CheekPuff"), 0.0, 1.0)
    if cheek > 0.05:
        for sx in (-1, 1):
            rings.append(((fx * 0.5 + sx * 54, 22.0), 6 + 10 * cheek))
    return {"outline": outline, "lines": lines, "points": points, "rings": rings}


def draw_face_glyph(v, found=True, size=BASE):
    """VTS 트래킹 값으로 얼굴 스켈레톤을 그려요 (VTS·VBridger 입력일 때 화면·썸네일용). BGR 이미지."""
    import cv2
    import numpy as np
    W, H = size
    s = min(W / BASE[0], H / BASE[1])
    img = np.full((H, W, 3), COLORS["bg"], np.uint8)
    g = lambda k: float(v.get(k, 0.0))
    cx = W / 2 - _clip(g("FaceAngleX"), -45, 45) * 1.5 * s
    cy = H / 2 + _clip(g("FaceAngleY"), -45, 45) * 1.2 * s
    roll = math.radians(_clip(g("FaceAngleZ"), -60, 60)) if found else 0.0
    cr, sr = math.cos(roll), math.sin(roll)
    th = max(1, round(2 * s))
    dot = max(1.5, 3 * s)
    AA = cv2.LINE_AA

    def P(x, y):    # 얼굴 좌표 → 화면 좌표 (기울임 → 크기 → 위치)
        return (cx + (x * cr + y * sr) * s, cy + (-x * sr + y * cr) * s)

    def arr(pts):
        return np.array([P(x, y) for x, y in pts], np.float32).round().astype(np.int32)

    shapes = face_shapes(v if found else {})
    col_out = COLORS["line"] if found else COLORS["dim"]
    for x, y in shapes["outline"]:
        q = P(x, y)
        cv2.circle(img, (round(q[0]), round(q[1])), max(1, round(dot * 0.6)), col_out, -1, AA)
    if not found:
        return img
    for pts, closed in shapes["lines"]:
        cv2.polylines(img, [arr(pts)], closed, COLORS["line"], th, AA)
    for (x, y), r in shapes["rings"]:
        q = P(x, y)
        cv2.circle(img, (round(q[0]), round(q[1])), max(2, round(r * s)), COLORS["point"], max(1, th - 1), AA)
    for x, y in shapes["points"]:
        q = P(x, y)
        cv2.circle(img, (round(q[0]), round(q[1])), max(1, round(dot)), COLORS["point"], -1, AA)
    return img
