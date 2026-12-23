"""학습: 데이터셋 만들기(말하면서 표정 합성 포함), 표정별 분류기, 모델 저장·불러오기."""
import random

from . import paths
from .features import nominal_fps, speech_indices, window_features, window_frames
from .logs import AppError, log
from .motions import detected_labels
from .paths import MODEL_VERSION

COMPAT_MODEL_VERSIONS = (3, MODEL_VERSION)   # 3: 창 길이를 프레임으로 저장하던 0.9.7 이전 모델
from .samples import load_segments


# ----------------------------------------------------------------------------
# 학습
# ----------------------------------------------------------------------------
def mix_with_talking(expr_frames, talk_frames, rng, idx):
    """표정 프레임의 '말하는 입' 값을 talking 프레임으로 바꿔 '말하면서 그 표정' 샘플 생성."""
    n, m = len(expr_frames), len(talk_frames)
    start = rng.randrange(m)
    talk_seq = talk_frames[[(start + i) % m for i in range(n)]]
    out = expr_frames.copy()
    out[:, idx] = talk_seq[:, idx]
    return out


def build_dataset(segs, cfg, w, mix, rng, names):
    """segments → (X, y, is_mixed). seg = (label, F) 또는 (label, F, keep_from)."""
    import numpy as np
    talk = cfg["talking_label"]
    mixable = {l["name"] for l in cfg["labels"] if l.get("allow_talking")}
    idx = speech_indices(names)
    segs = [(sg[0], sg[1], sg[2] if len(sg) > 2 else 0) for sg in segs]
    Xs, ys, mixed = [], [], []
    for label, F, k in segs:
        if len(F) - k <= 0:
            continue
        Xs.append(window_features(F, w)[k:]); ys += [label] * (len(F) - k); mixed += [False] * (len(F) - k)
    talk_frames = [F[k:] for l, F, k in segs if l == talk and len(F) > k]
    if mix and talk_frames and mixable and idx:
        T = np.vstack(talk_frames)
        for label, F, k in segs:
            if label in mixable and len(F) > k:
                M = mix_with_talking(F, T, rng, idx)
                Xs.append(window_features(M, w)[k:]); ys += [label] * (len(F) - k); mixed += [True] * (len(F) - k)
    if not Xs:
        return np.zeros((0, len(names) * 2)), np.array([]), np.array([], bool)
    return np.vstack(Xs), np.array(ys), np.array(mixed)


def make_classifier():
    from sklearn.ensemble import RandomForestClassifier
    return RandomForestClassifier(n_estimators=150, max_depth=16, min_samples_leaf=3,
                                  class_weight="balanced", random_state=0, n_jobs=-1)


class MultiDetector:
    """표정마다 '이 표정인가 / 아닌가'를 독립적으로 판단 (다중 레이블). 모든 표정을 한 번에 예측."""

    def __init__(self, X, y, labels):
        import numpy as np
        self.labels = [l for l in labels if 0 < (y == l).sum() < len(y)]
        if not self.labels:
            self.model = None
            return
        Y = np.stack([(y == l).astype(int) for l in self.labels], axis=1)
        self.model = make_classifier().fit(X, Y[:, 0] if Y.shape[1] == 1 else Y)
        self.model.set_params(n_jobs=1)

    def proba(self, X):
        import numpy as np
        out = self.model.predict_proba(X)
        if not isinstance(out, list):
            out = [out]
        return np.stack([o[:, 1] for o in out], axis=1)


def split_for_validation(segs, w):
    by_label = {}
    for l, F in segs:
        by_label.setdefault(l, []).append(F)
    tr, te = [], []
    for l, Fs in by_label.items():
        if len(Fs) >= 3:
            tr += [(l, F) for F in Fs[:-1]]
            te.append((l, Fs[-1]))
            continue
        for F in Fs:
            cut = int(len(F) * 0.8)
            if len(F) - cut > w // 2 + 5:
                tr.append((l, F[:cut]))
                te.append((l, F, cut + w // 2))
            else:
                tr.append((l, F))
    return tr, te


def train_model(cfg):
    """학습하고 모델을 저장해요. 반환: {"counts", "rows"(검증 표), "labels"}"""
    import joblib
    win_sec = float(cfg["detection"]["window_sec"])
    fps = nominal_fps(cfg)
    w = window_frames(win_sec, fps)     # 녹화에는 시각이 없어서, 녹화할 때 입력 속도로 프레임 수를 정해요
    mix = bool(cfg["train"]["mix_talking"])
    talk = cfg["talking_label"]
    rng = random.Random(0)
    segs, names = load_segments()
    labels = detected_labels(cfg)
    mixable = {l["name"] for l in cfg["labels"] if l.get("allow_talking")}

    totals = {}
    for l, F in segs:
        totals[l] = totals.get(l, 0) + len(F)
    log(f"입력: {paths.SOURCE} ({len(names)}개 값)")
    log("레이블별 샘플 수:")
    for l, n in sorted(totals.items()):
        warn = "  ← 너무 적어요 (150개 이상 권장)" if n < 150 else ""
        tag = " (감지 대상)" if l in labels else " (반례로만 사용)"
        log(f"  {l:>16}: {n}{tag}{warn}")
    missing = [l for l in labels if l not in totals]
    if missing:
        log(f"[경고] 녹화되지 않아 학습에서 빠지는 레이블: {missing}")
    if mix and mixable and talk not in totals:
        log(f"[경고] '{talk}' 녹화가 없어서 '말하면서 표정' 합성 데이터를 만들 수 없어요.")

    rows = []
    tr, te = split_for_validation(segs, w)
    Xtr, ytr, _ = build_dataset(tr, cfg, w, mix, rng, names)
    Xte, yte, mte = build_dataset(te, cfg, w, mix, rng, names)
    if len(Xte) and len(Xtr):
        dets = MultiDetector(Xtr, ytr, labels)
        if dets.labels:
            log("\n검증 결과 (학습에 안 쓴 구간으로 평가, 기준 확률 0.5)")
            log(f"  {'표정':>14} | {'잡아냄':>6} | {'말하며 잡아냄':>8} | {'talking 오발동':>9} | {'기타 오발동':>7}")
            P = dets.proba(Xte)
            for j, lab in enumerate(dets.labels):
                p = P[:, j] >= 0.5
                pos, posm = (yte == lab) & ~mte, (yte == lab) & mte
                negt, nego = (yte == talk), (yte != lab) & (yte != talk)
                val = lambda m: float(p[m].mean()) if m.any() else None
                row = {"label": lab, "recall": val(pos), "recall_talking": val(posm),
                       "fp_talking": val(negt), "fp_other": val(nego)}
                rows.append(row)
                f = lambda x: f"{x * 100:5.0f}%" if x is not None else "    -"
                log(f"  {lab:>14} | {f(row['recall']):>6} | {f(row['recall_talking']):>10} | "
                    f"{f(row['fp_talking']):>12} | {f(row['fp_other']):>9}")
            log("  · 잡아냄은 높을수록, 오발동은 낮을수록 좋아요.")

    X, y, _ = build_dataset(segs, cfg, w, mix, rng, names)
    dets = MultiDetector(X, y, labels)
    if not dets.labels:
        raise AppError("학습할 수 있는 표정이 없어요. 감지할 표정과 neutral을 모두 녹화했는지 확인하세요.")
    paths.SRC_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump({"version": MODEL_VERSION, "detectors": dets, "features": names,
                 "window": w, "window_sec": win_sec, "fps": fps, "source": paths.SOURCE}, paths.MODEL_PATH)
    log(f"\n모델 저장 완료 ({len(dets.labels)}개 표정) → {paths.MODEL_PATH}")
    return {"counts": totals, "rows": rows, "labels": dets.labels}


def load_model():
    import joblib
    if not paths.MODEL_PATH.exists():
        raise AppError(f"학습된 모델이 없어요 ({paths.SOURCE} 입력). 먼저 [학습]을 하세요.")
    bundle = joblib.load(paths.MODEL_PATH)
    if bundle.get("version") not in COMPAT_MODEL_VERSIONS or bundle.get("source") != paths.SOURCE:
        raise AppError("이전 버전 모델이에요. [학습]을 다시 하세요. (녹화 데이터는 그대로 쓸 수 있어요)")
    if bundle.get("version") == 3:
        # 0.9.7 이전 모델: 창 길이가 프레임 수(30fps 기준)로만 저장돼 있어요 → 초로 바꿔서 그대로 써요
        bundle.setdefault("fps", 30.0)
        bundle.setdefault("window_sec", bundle["window"] / bundle["fps"])
    return bundle


def predict_all(dets, x):
    import numpy as np
    p = dets.proba(np.asarray(x)[None, :])[0]
    return dict(zip(dets.labels, map(float, p)))
