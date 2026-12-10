"""트래킹 값으로 그리는 얼굴 그림 (VTS·VBridger 입력의 미리보기·썸네일)."""


# 얼굴 그림에 쓰는 이름 (VBridger 출력 이름이 같으면 그 값으로 그려요)
GLYPH_KEYS = {"FaceAngleX", "FaceAngleY", "CheekPuff", "Brows", "EyeOpenLeft", "EyeOpenRight", "BrowLeftY",
              "BrowRightY", "EyeLeftX", "EyeLeftY", "EyeRightX", "EyeRightY", "MouthOpen", "MouthSmile", "MouthX"}


def draw_face_glyph(v, found=True, size=(320, 240)):
    """VTS 트래킹 값으로 간단한 얼굴 그림을 그려요 (VTS 입력일 때 화면·썸네일용)."""
    import cv2
    import numpy as np
    W, H = size
    img = np.full((H, W, 3), (42, 38, 36), np.uint8)
    if not found:
        cv2.putText(img, "NO FACE", (W // 2 - 60, H // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (90, 90, 230), 2)
        return img
    g = lambda k, d=0.0: float(v.get(k, d))
    cx = W // 2 - int(g("FaceAngleX") * 1.5)
    cy = H // 2 + int(g("FaceAngleY") * 1.2)
    skin, line = (196, 214, 238), (60, 60, 70)
    cv2.ellipse(img, (cx, cy), (78, 92), 0, 0, 360, skin, -1)
    cheek = g("CheekPuff")
    if cheek > 0.05:
        for sx in (-1, 1):
            cv2.circle(img, (cx + sx * 48, cy + 22), int(10 + 14 * cheek), (170, 170, 240), -1)
    brows = g("Brows", 0.5)
    for sx, eo, by in ((-1, g("EyeOpenLeft", 1), g("BrowLeftY", brows)), (1, g("EyeOpenRight", 1), g("BrowRightY", brows))):
        ex, ey = cx + sx * 30, cy - 18
        h = max(1, int(12 * min(max(eo, 0), 1.2)))
        cv2.ellipse(img, (ex, ey), (12, h), 0, 0, 360, (250, 250, 250), -1)
        cv2.ellipse(img, (ex, ey), (12, h), 0, 0, 360, line, 2)
        if h > 3:
            px = ex + int(g("EyeRightX" if sx > 0 else "EyeLeftX") * 6)
            py = ey - int(g("EyeRightY" if sx > 0 else "EyeLeftY") * 4)
            cv2.circle(img, (px, py), max(2, min(h, 6)), line, -1)
        yb = ey - 22 - int((by - 0.5) * 20)
        cv2.line(img, (ex - 13, yb), (ex + 13, yb), line, 3)
    mo, sm = min(max(g("MouthOpen"), 0), 1), g("MouthSmile", 0.5)
    mx = cx + int(g("MouthX") * 10)
    my = cy + 42
    curve = int((sm - 0.5) * 24)
    pts = np.array([(mx - 26, my - curve // 2), (mx, my + curve), (mx + 26, my - curve // 2)], np.int32)
    if mo > 0.08:
        cv2.ellipse(img, (mx, my + curve // 2), (22, int(4 + 22 * mo)), 0, 0, 360, (60, 40, 120), -1)
    cv2.polylines(img, [pts], False, line, 3)
    if g("TongueOut") > 0.3:
        cv2.ellipse(img, (mx, my + 14), (10, 9), 0, 0, 360, (110, 110, 235), -1)
    roll = g("FaceAngleZ")
    if abs(roll) > 0.5:
        M = cv2.getRotationMatrix2D((cx, cy), roll, 1.0)
        img = cv2.warpAffine(img, M, (W, H), borderValue=(42, 38, 36))
    return img
