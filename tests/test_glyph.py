"""얼굴 스켈레톤 그림: 값에 따라 모양이 맞게 바뀌는지, 크기·얼굴 없음·테마 색"""
import os, sys, tempfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import cv2
from vface.inputs import glyph
from vface.inputs.glyph import draw_face_glyph, face_shapes

fails = []
def check(ok, msg):
    print(("OK  " if ok else "FAIL") + "  " + msg)
    if not ok: fails.append(msg)

tmp = Path(tempfile.gettempdir()) / "app_glyph"; tmp.mkdir(parents=True, exist_ok=True)

def mouth(v):
    """입 선(마지막 입 모양): 입꼬리 높이, 가운데 높이, 닫힌 모양인지"""
    sh = face_shapes(v)
    pts, closed = [l for l in sh["lines"] if len(l[0]) >= 17][-1]
    return pts[0][1], pts[8][1], closed

# 1) 입: 웃으면 입꼬리가 가운데보다 위, 시무룩하면 아래 (화면 y는 아래가 +)
lc, mid, _ = mouth({"MouthSmile": 1})
check(lc < mid, "웃음 → 입꼬리가 위로")
lc, mid, _ = mouth({"MouthSmile": 0})
check(lc > mid, "시무룩 → 입꼬리가 아래로")
check(mouth({"MouthOpen": 0})[2] is False and mouth({"MouthOpen": 0.8})[2] is True, "입을 벌리면 닫힌 입 모양(위·아래 입술)")

# 2) 눈: 감으면 눈동자 점이 없어지고, 뜨면 생겨요
n_open = len(face_shapes({})["points"])
n_wink = len(face_shapes({"EyeOpenLeft": 0})["points"])
n_shut = len(face_shapes({"EyeOpenLeft": 0, "EyeOpenRight": 0})["points"])
check(n_open - n_wink == 1 and n_open - n_shut == 2, f"감은 눈은 눈동자 점 없음 ({n_open}/{n_wink}/{n_shut})")

# 3) 눈동자가 시선 값을 따라가요
px0 = face_shapes({})["points"][0][0]
px1 = face_shapes({"EyeLeftX": 1})["points"][0][0]
check(px1 > px0, "EyeLeftX → 눈동자가 옆으로")

# 4) 눈썹: 찌푸리면 안쪽 끝이 바깥보다 낮고, 올리면 전체가 위로
def brow(v):
    sh = face_shapes(v)
    return [l[0] for l in sh["lines"] if len(l[0]) == 2][0]      # 왼쪽 눈썹 [안쪽, 바깥]
inner, outer = brow({"Brows": 0})
check(inner[1] > outer[1], "찌푸림 → 눈썹 안쪽이 내려감")
check(brow({"Brows": 1})[0][1] < brow({"Brows": 0.5})[0][1], "눈썹 올림 → 위로")

# 5) 볼·혀는 값이 있을 때만
check(not face_shapes({})["rings"] and len(face_shapes({"CheekPuff": 1})["rings"]) == 2, "볼 부풀리기 → 동그라미 2개")
check(len(face_shapes({"TongueOut": 1, "MouthOpen": 0.5})["lines"]) == len(face_shapes({"MouthOpen": 0.5})["lines"]) + 1,
      "혀 내밀기 → 선 하나 더")

# 6) 그림: 크기, 배경색, 점 색이 실제로 칠해졌는지
img = draw_face_glyph({"MouthSmile": 1})
check(img.shape == (240, 320, 3) and img.dtype == np.uint8, "기본 크기 320×240")
check(tuple(int(x) for x in img[0, 0]) == glyph.COLORS["bg"], "배경 = 배경색")
check(int((img == np.array(glyph.COLORS["point"], np.uint8)).all(-1).sum()) > 20, "움직이는 점이 점 색으로 칠해짐")
small = draw_face_glyph({"MouthOpen": 1}, size=(160, 120))
check(small.shape == (120, 160, 3) and int((small != small[0, 0]).any(-1).sum()) > 200, "작은 썸네일 크기에서도 그려짐")
for a in (-90, 0, 90):      # 너무 큰 각도도 화면 밖으로 나가며 죽지 않아요
    draw_face_glyph({"FaceAngleX": a, "FaceAngleY": a, "FaceAngleZ": a})
check(True, "큰 각도 값에도 오류 없음")

# 7) 얼굴이 없으면 흐린 윤곽만 (점 색 없음)
nf = draw_face_glyph({"MouthSmile": 1}, found=False)
check(int((nf == np.array(glyph.COLORS["point"], np.uint8)).all(-1).sum()) == 0
      and int((nf != nf[0, 0]).any(-1).sum()) > 0, "얼굴 없음 → 흐린 윤곽만")

# 8) 색 바꾸기: '#rrggbb'는 BGR로
old = dict(glyph.COLORS)
glyph.set_colors(bg="#102030", point="#ff0000")
check(glyph.COLORS["bg"] == (48, 32, 16) and glyph.COLORS["point"] == (0, 0, 255), "set_colors: #rrggbb → BGR")
glyph.COLORS.update(old)

# 9) GUI 테마를 바꾸면 그림 색도 미리보기 칸 색으로
from PySide6.QtWidgets import QApplication
import gui_theme as theme
app = QApplication(sys.argv)
for mode in ("light", "dark"):
    theme.apply(mode, force=True)
    check(glyph.COLORS["bg"] == glyph._bgr(theme.c("preview")) and glyph.COLORS["point"] == glyph._bgr(theme.c("glyph_point")),
          f"{mode} 테마 → 그림 배경 = 미리보기 칸 색")

S = [{}, {"MouthSmile": 1, "EyeOpenLeft": 0.6, "EyeOpenRight": 0.6}, {"MouthOpen": 0.9, "Brows": 1},
     {"Brows": 0, "MouthSmile": 0.1}, {"EyeOpenLeft": 0, "MouthSmile": 0.8}, {"CheekPuff": 1},
     {"TongueOut": 1, "MouthOpen": 0.5}, {"FaceAngleX": 20, "FaceAngleZ": 15, "EyeLeftX": 0.8, "EyeRightX": 0.8}]
grid = np.vstack([np.hstack([draw_face_glyph(v) for v in S[i:i + 4]]) for i in (0, 4)])
cv2.imwrite(str(tmp / "glyph_samples.png"), grid)
print("그림:", tmp / "glyph_samples.png")
print("실패:", fails if fails else "없음")
sys.exit(1 if fails else 0)
