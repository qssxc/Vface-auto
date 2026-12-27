"""방송 녹화에서 표정 후보·새 패턴 찾기 → 검토 페이지 → 학습 데이터에 추가."""
import csv
import json
import random
import time
from pathlib import Path

from . import paths
from .config import free_key, save_config
from .features import WIN_EPS, head_indices, window_features
from .inputs.vbridger import gone_names, has_face_values
from .logs import AppError, log
from .samples import load_segments, migrate_old_csv, samples_header_names
from .training import build_dataset, load_model


# ----------------------------------------------------------------------------
# 방송 녹화 읽기와 정리
# ----------------------------------------------------------------------------
def load_stream(sess_dir, names):
    """방송 녹화를 읽어 names 순서로 맞춰요 (없는 값은 0)."""
    import numpy as np
    with open(sess_dir / "frames.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    F = np.zeros((n, len(names)))
    face = np.zeros(n, bool)
    mark = np.zeros(n, bool)
    t = np.zeros(n)
    have = [k for k in names if rows and k in rows[0]]
    idx = [names.index(k) for k in have]
    for i, r in enumerate(rows):
        t[i] = float(r["t"])
        mark[i] = r["mark"] == "1"
        if r["face"] == "1":
            face[i] = True
            F[i, idx] = [float(r[k]) for k in have]
    return F, face, mark, t


def unlike_names(sess_dir, names):
    """이 VBridger 방송 녹화의 값이 names와 크게 다른지: 웃음·눈·고개 값이 없거나(0.9.8까지의 녹화) 다른 VBridger 설정으로 녹화함.
    없는 값을 0으로 채우면 이상한 얼굴이 돼서, 엉뚱한 후보가 나오거나 학습 데이터가 망가져요."""
    if paths.SOURCE != "vbridger":
        return False
    with open(sess_dir / "frames.csv", newline="", encoding="utf-8") as f:
        have = next(csv.reader(f), [])
    no_face = has_face_values(names) and not has_face_values(have)
    return no_face or bool(gone_names(names, have))


def face_runs(face):
    """True가 이어지는 구간 [(시작, 끝)] (끝은 포함하지 않아요)."""
    runs, s = [], None
    for i, v in enumerate(face):
        if v and s is None:
            s = i
        elif not v and s is not None:
            runs.append((s, i)); s = None
    if s is not None:
        runs.append((s, len(face)))
    return runs


def session_fps(t):
    """방송 녹화가 실제로 받은 속도 (프레임/초)."""
    import numpy as np
    d = np.diff(np.asarray(t, dtype=float))
    d = d[d > 0]
    return float(1.0 / np.median(d)) if len(d) else 30.0


def sec2frames(sec, fps):
    return max(1, int(round(float(sec) * float(fps))))


def frozen_frames(F, face, t, still_sec):
    """값이 still_sec 넘게 완전히 똑같은 프레임. 추적이 끊겨도 얼굴 있음(face=1)으로 기록되는 구간이에요."""
    import numpy as np
    n = len(F)
    out = np.zeros(n, bool)
    if n < 2:
        return out
    same = np.zeros(n, bool)
    same[1:] = face[1:] & face[:-1] & (np.abs(F[1:] - F[:-1]).max(1) < 1e-6)
    for s, e in face_runs(same):
        s0 = s - 1          # 값이 멈춘 첫 프레임
        if t[e - 1] - t[s0] >= still_sec:
            out[s0:e] = True
    return out


def usable_mask(F, face, t, mc, extra_before=0.0):
    """얼굴을 놓친 구간과 그 앞뒤(loss_pad_sec)를 버린 나머지. 놓쳤다고 알기 전(값이 멈춘 동안)도 소급해서 버려요."""
    import numpy as np
    lost = ~face | frozen_frames(F, face, t, float(mc["still_sec"]))
    bad = lost.copy()
    pad = float(mc["loss_pad_sec"])
    for s, e in face_runs(lost):
        a = np.searchsorted(t, t[s] - pad - extra_before, side="left")
        b = np.searchsorted(t, t[e - 1] + pad, side="right")
        bad[a:b] = True
    return ~bad


def judge_mask(usable, t, win):
    """다시 잡힌 직후에는 창 길이(win초)가 다 찰 때까지 판정을 쉬어요."""
    import numpy as np
    ok = np.zeros(len(usable), bool)
    for s, e in face_runs(usable):
        k = s + int(np.searchsorted(t[s:e], t[s] + win - WIN_EPS, side="left"))
        ok[k:e] = True
    return ok


def stream_window_features(F, usable, t, win):
    """끊기지 않은 구간마다 따로 시간 창 특징을 만들어요 (창이 끊긴 곳을 넘지 않게)."""
    import numpy as np
    X = np.zeros((len(F), F.shape[1] * 2))
    for s, e in face_runs(usable):
        X[s:e] = window_features(F[s:e], win, t[s:e])
    return X


def head_busy(F, X, hix, usable, t, win, mc, names):
    """머리가 평소 자세보다 크게 돌아가 있거나 빠르게 움직인 프레임 (앞뒤로 창 길이만큼 넓혀요).
    머리 값은 새로움 특징에서는 빼고 이 필터로만 써요."""
    import numpy as np
    busy = np.zeros(len(F), bool)
    if not hix or usable.sum() < 10:
        return busy
    k = F.shape[1]
    H = F[usable][:, hix]
    med = np.median(H, 0)
    mad = 1.4826 * np.median(np.abs(H - med), 0)
    spread = np.percentile(H, 99, 0) - np.percentile(H, 1, 0)
    floor = np.array([2.0 if ("angle" in names[i].lower() or "rot" in names[i].lower()) else 0.02 for i in hix])
    scale = np.maximum(np.maximum(mad, 0.1 * spread), floor)
    pose = (np.abs(X[:, hix] - med) / scale).max(1)
    motion = (X[:, [k + i for i in hix]] / scale).max(1)
    raw = usable & ((pose > float(mc["head_pose_limit"])) | (motion > float(mc["head_motion_limit"])))
    for s, e in face_runs(raw):
        a = np.searchsorted(t, t[s] - win, side="left")
        b = np.searchsorted(t, t[e - 1] + win, side="right")
        busy[a:b] = True
    return busy


def find_episodes(score, on, keep, min_len, max_gap):
    eps, s = [], None
    for i, v in enumerate(score):
        if s is None and v >= on:
            s = i
        elif s is not None and v < keep:
            eps.append([s, i]); s = None
    if s is not None:
        eps.append([s, len(score)])
    merged = []
    for s, e in eps:
        if merged and s - merged[-1][1] <= max_gap:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if e - s >= min_len]


def split_long(eps, max_len, min_len):
    """max_len보다 긴 구간을 잘라요 (짧게 남는 끝 조각은 버려요)."""
    out = []
    for s, e in eps:
        if e - s <= max_len:
            out.append((s, e)); continue
        for a in range(s, e, max_len):
            b = min(e, a + max_len)
            if b - a >= min_len:
                out.append((a, b))
    return out


def load_applied():
    if paths.APPLIED_PATH.exists():
        return json.loads(paths.APPLIED_PATH.read_text(encoding="utf-8"))
    return {"ids": [], "reviews": []}


def pick_thumbs(thumb_idx, s, peak, e):
    import bisect
    out = []
    for f in (s, peak, max(s, e - 1)):
        if not thumb_idx:
            out.append(""); continue
        j = bisect.bisect_left(thumb_idx, f)
        cands = [thumb_idx[k] for k in (j - 2, j - 1, j, j + 1) if 0 <= k < len(thumb_idx)]
        inside = [c for c in cands if s <= c < e]
        out.append(min(inside or cands, key=lambda x: abs(x - f)))
    return out


def select_candidates(eps, max_n):
    eps = sorted(eps, key=lambda e: -e["peak"])
    strong = [e for e in eps if e["peak"] >= 0.7]
    weak = [e for e in eps if e["peak"] < 0.7]
    n_weak = min(len(weak), max(max_n // 3, max_n - len(strong)))
    if n_weak and len(weak) > n_weak:
        step = len(weak) / n_weak
        weak = [weak[int(i * step)] for i in range(n_weak)]
    else:
        weak = weak[:n_weak]
    strong = strong[:max_n - len(weak)]
    marked = [e for e in eps if e["marked"] and e not in strong and e not in weak]
    return sorted(strong + weak + marked, key=lambda e: -e["peak"])


# ----------------------------------------------------------------------------
# 새로움 기준
# ----------------------------------------------------------------------------
def heldout_parts(segs, w, block):
    """녹화를 구간 단위로 두 묶음(A/B)으로 나눠요. 같은 표정 녹화가 2개 이상이면 녹화 하나씩 번갈아,
    하나뿐이면 block 프레임 조각으로 잘라 번갈아요. 이웃 프레임끼리 비교하지 않으려는 거예요."""
    by_label = {}
    for sg in segs:
        by_label.setdefault(sg[0], []).append(sg[1])
    A, B = [], []
    for l, Fs in by_label.items():
        pieces = Fs if len(Fs) >= 2 else [F[i:i + block] for F in Fs for i in range(0, len(F), block)]
        for i, P in enumerate(pieces):
            if len(P) >= w + 5:
                (A if i % 2 == 0 else B).append((l, P, w - 1))   # 창이 다 찬 프레임만
    return A, B


def novelty_threshold(segs, cfg, w, rng, names, cols, scaler, mc, fps):
    """학습 녹화 안에서 '떼어 둔 구간'이 나머지와 얼마나 떨어져 있는지 → 새로움 거리 기준."""
    import numpy as np
    from sklearn.neighbors import NearestNeighbors
    block = max(sec2frames(mc["novelty_block_sec"], fps), 2 * w)
    A, B = heldout_parts(segs, w, block)
    sub = lambda M, n: M[np.random.default_rng(0).choice(len(M), n, replace=False)] if len(M) > n else M
    Xa = build_dataset(A, cfg, w, False, rng, names)[0][:, cols] if A else np.zeros((0, len(cols)))
    Xb = build_dataset(B, cfg, w, False, rng, names)[0][:, cols] if B else np.zeros((0, len(cols)))
    if len(Xa) and len(Xb):
        Za, Zb = scaler.transform(Xa), scaler.transform(Xb)
        d1 = NearestNeighbors(n_neighbors=1).fit(sub(Za, 6000)).kneighbors(sub(Zb, 3000), 1)[0][:, 0]
        d2 = NearestNeighbors(n_neighbors=1).fit(sub(Zb, 6000)).kneighbors(sub(Za, 3000), 1)[0][:, 0]
        held = np.concatenate([d1, d2])
    else:   # 녹화가 너무 짧아 나눌 수 없을 때: 예전처럼 녹화마다 8:2로 잘라요
        tr = [(sg[0], sg[1][:int(len(sg[1]) * 0.8)]) for sg in segs if len(sg[1]) >= 10]
        te = [(sg[0], sg[1][int(len(sg[1]) * 0.8):]) for sg in segs if len(sg[1]) >= 10]
        Xtr = scaler.transform(build_dataset(tr, cfg, w, False, rng, names)[0][:, cols])
        Xte = scaler.transform(build_dataset(te, cfg, w, False, rng, names)[0][:, cols])
        held = NearestNeighbors(n_neighbors=1).fit(sub(Xtr, 6000)).kneighbors(sub(Xte, 3000), 1)[0][:, 0]
    return float(np.percentile(held, mc["novelty_percentile"])) * float(mc["novelty_scale"])


def cluster_order(clusters, hours, cap_per_hour):
    """여러 방송에 걸쳐 나온 패턴 먼저, 그다음 방송 1시간당 횟수(상한 있음)가 많은 순.
    한 방송에서 계속 나온 것(버릇·자세)이 가끔 반복되는 표정을 밀어내지 않게 해요."""
    for c in clusters:
        by = {}
        for e in c["episodes"]:
            by[e["session"]] = by.get(e["session"], 0) + 1
        c["sessions"] = len(by)
        c["score"] = sum(min(n, max(2, int(round(cap_per_hour * hours.get(s, 0.0))))) for s, n in by.items())
        total_h = sum(hours.get(s, 0.0) for s in by) or 1.0
        c["per_hour"] = round(len(c["episodes"]) / total_h, 1)
    return sorted(clusters, key=lambda c: (-(c["marked"] > 0), -c["sessions"], -c["score"], -len(c["episodes"])))


# ----------------------------------------------------------------------------
# 후보 찾기: mine
# ----------------------------------------------------------------------------
def mine(cfg, sessions=None, open_browser=True):
    """방송 녹화에서 후보·새 패턴을 찾아 검토 페이지를 만들어요. 반환: 페이지 경로."""
    import math
    import warnings
    import numpy as np
    from sklearn.cluster import HDBSCAN
    from sklearn.metrics import pairwise_distances
    from sklearn.neighbors import NearestNeighbors
    from sklearn.preprocessing import StandardScaler

    mc = cfg["mine"]
    bundle = load_model()
    dets, names = bundle["detectors"], bundle["features"]
    w0, win, fps0 = int(bundle["window"]), float(bundle["window_sec"]), float(bundle["fps"])
    all_sess = sorted(p for p in paths.STREAMS_DIR.glob("*") if (p / "frames.csv").exists()) if paths.STREAMS_DIR.exists() else []
    if sessions:
        all_sess = [p for p in all_sess if p.name in sessions]
    if not all_sess:
        raise AppError("방송 녹화가 없어요. 먼저 [방송 녹화]나 [실행 + 방송 녹화]로 녹화하세요.")
    segs, seg_names = load_segments()
    if seg_names != names:
        raise AppError("학습한 뒤에 녹화하는 값이 바뀌었어요. [학습]을 다시 한 다음 후보를 찾아 주세요.")
    old = [p for p in all_sess if unlike_names(p, names)]
    all_sess = [p for p in all_sess if p not in old]
    if not all_sess:
        raise AppError("고른 방송 녹화는 예전 버전이나 다른 VBridger 설정으로 녹화한 거라 지금 모델로 볼 수 없어요. "
                       "방송 녹화를 새로 해 주세요.")
    if old:
        log(f"[안내] 예전 버전이나 다른 VBridger 설정으로 녹화한 방송 {len(old)}개는 빼고 찾아요: {', '.join(p.name for p in old)}")
    applied = set(load_applied()["ids"])

    # 새로움 특징: 머리 방향·위치 값은 빼요 (머리만 돌려도 '새 표정'이 되지 않게)
    k = len(names)
    hix = head_indices(names)
    keep = [i for i in range(k) if i not in hix]
    cols = keep + [k + i for i in keep]
    rng = random.Random(0)
    Xk = build_dataset(segs, cfg, w0, False, rng, names)[0][:, cols]
    scaler = StandardScaler().fit(Xk)
    sub = lambda A, n: A[np.random.default_rng(0).choice(len(A), n, replace=False)] if len(A) > n else A
    novelty_th = novelty_threshold(segs, cfg, w0, rng, names, cols, scaler, mc, fps0)
    nn = NearestNeighbors(n_neighbors=1).fit(sub(scaler.transform(Xk), 6000))
    extra_before = float(cfg["input"].get("vbridger_still_sec", 1.0)) if paths.SOURCE == "vbridger" else 0.0

    # 1단계: 방송마다 정리 (끊김 앞뒤 버리기 → 시간 창 특징 → 표정 확률 → 머리 필터 → 학습 녹화와의 거리)
    label_eps = {l: [] for l in dets.labels}
    prep = []
    total_sec = 0.0
    hours = {}
    stats = {"lost": 0.0, "head": 0.0, "common": 0.0, "long": 0}
    pool, pool_sec = [], 0.0
    for sess in all_sess:
        F, face, mark, t = load_stream(sess, names)
        if not face.any():
            continue
        dur = float(t[-1] - t[0]) if len(t) else 0.0
        total_sec += t[-1] if len(t) else 0
        hours[sess.name] = dur / 3600.0
        fps = session_fps(t)
        usable = usable_mask(F, face, t, mc, extra_before)
        judge = judge_mask(usable, t, win)
        stats["lost"] += float((face & ~judge).sum()) / fps
        X = stream_window_features(F, usable, t, win)
        P = np.zeros((len(F), len(dets.labels)))
        if judge.any():
            P[judge] = dets.proba(X[judge])
        busy = head_busy(F, X, hix, usable, t, win, mc, names)
        cand = judge & ~busy
        stats["head"] += float((judge & busy).sum()) / fps
        zf = lambda ii, X=X: scaler.transform(X[ii][:, cols])     # 새로움 특징 (필요한 프레임만 계산)
        step = max(1, int(round(fps / 10)))
        idx = np.where(cand)[0][::step]
        d = np.zeros(len(F))
        if len(idx):
            dd = nn.kneighbors(zf(idx), 1)[0][:, 0]
            for j, i in enumerate(idx):
                d[i:i + step] = dd[j]
        d[~cand] = 0
        pstep = max(1, int(round(fps / 4)))      # 평소 얼굴 모음: 0.25초마다 한 프레임
        pidx = np.where(cand)[0][::pstep]
        if len(pidx):
            pool.append(zf(pidx)); pool_sec += len(pidx) * pstep / fps
        # 긴 방송을 여러 개 분석해도 메모리가 넘치지 않게 필요한 것만 작게 남겨요
        prep.append(dict(sess=sess, n=len(F), mark=mark, t=t, fps=fps, X=X.astype(np.float32), P=P, judge=judge,
                         cand=cand, d=d, step=step))
        del F

    # '평소 얼굴': 방송 전체에서 오래(common_min_sec 이상, 방송 시간의 common_ratio 이상) 보인 얼굴은 새롭지 않아요
    pool = np.vstack(pool) if pool else np.zeros((0, len(cols)))
    common_nn, k_common = None, 0
    if len(pool):
        need_sec = max(float(mc["common_min_sec"]), float(mc["common_ratio"]) * pool_sec)
        per_pt = pool_sec / len(pool)
        pz = sub(pool, 20000)
        k_common = int(math.ceil(need_sec / per_pt * len(pz) / len(pool)))
        if 1 <= k_common <= len(pz):
            common_nn = NearestNeighbors(n_neighbors=k_common).fit(pz)

    novel_eps = []
    for pr in prep:
        sess, n, mark, t, fps, X, P, judge, cand, d = (pr[x] for x in ("sess", "n", "mark", "t", "fps", "X", "P",
                                                                      "judge", "cand", "d"))
        thumb_idx = sorted(int(p.stem) for p in (sess / "thumbs").glob("*.jpg"))
        rel = lambda i, sess=sess: f"../streams/{sess.name}/thumbs/{i}.jpg" if i != "" else ""
        min_len, max_gap = sec2frames(mc["min_sec"], fps), sec2frames(mc["max_gap_sec"], fps)
        max_len = sec2frames(mc["max_episode_sec"], fps)
        sh = int(round(win * fps / 2))

        def make_ep(s, e, label, peak_i, peak, raw=False):
            # 시간 창은 실제보다 약 창 길이의 절반만큼 늦게 켜지고 꺼져요 → 실제 표정이 있던 프레임으로 당겨요
            if not raw:
                s, e, peak_i = max(0, s - sh), max(1, e - sh), max(0, peak_i - sh)
                e = max(e, s + 1)
            inside = judge[s:e]
            Xi = (X[s:e][inside] if inside.any() else X[s:e]).astype(float)
            return {"id": f"{sess.name}:{s}-{e}:{label}", "session": sess.name, "start": int(s), "end": int(e),
                    "label": label, "peak": round(float(peak), 3), "t0": float(t[s]), "t1": float(t[e - 1]),
                    "marked": bool(mark[s:e].any()),
                    "thumbs": [rel(i) for i in pick_thumbs(thumb_idx, s, peak_i, e)],
                    "_X": np.median(Xi[:, cols], 0)}

        for j, lab in enumerate(dets.labels):
            eps = find_episodes(P[:, j], mc["episode_on"], mc["episode_keep"], min_len, max_gap)
            for s, e in split_long(eps, max_len, min_len):
                pk = s + int(P[s:e, j].argmax())
                ep = make_ep(s, e, lab, pk, P[pk, j])
                if ep["id"] not in applied:
                    label_eps[lab].append(ep)

        win_f = sec2frames(win, fps)
        near_known = np.zeros(n, bool)
        for i in np.where(P.max(1) >= mc["episode_on"])[0]:
            near_known[max(0, i - win_f):i + win_f + 1] = True
        far = cand & (d > novelty_th) & ~near_known
        common = np.zeros(n, bool)
        if common_nn is not None and far.any():
            step = pr["step"]
            qi = np.where(far)[0][::step]
            kd = common_nn.kneighbors(scaler.transform(X[qi][:, cols].astype(float)), k_common)[0][:, -1]
            for j, i in enumerate(qi):
                common[i:i + step] = kd[j] <= novelty_th
            common &= far
            stats["common"] += float(common.sum()) / fps
            for i in np.where(common)[0]:     # 평소 얼굴로 들어가고 나오는 순간(창이 섞인 프레임)도 빼요
                common[max(0, i - win_f):i + win_f + 1] = True
        novel = (far & ~common).astype(float)
        spans = []
        for s, e in find_episodes(novel, 0.5, 0.5, sec2frames(mc["novel_min_sec"], fps), max_gap):
            if e - s > max_len and not mark[s:e].any():
                stats["long"] += 1       # 너무 길면 표정이 아니라 자세가 바뀐 걸로 봐요
                continue
            spans.append((s, e))
        covered = np.zeros(n, bool)
        for s, e in spans:
            covered[s:e] = True
        for ep in label_eps.values():
            for x in ep:
                if x["session"] == sess.name:
                    covered[x["start"]:x["end"]] = True
        mark_peak = {}
        before, after = sec2frames(0.5, fps), sec2frames(1.5, fps)
        for m in np.where(mark & ~covered)[0]:
            s, e = max(0, m - before), min(n, m + after)
            if judge[s:e].sum() >= min_len:
                spans.append((s, e)); covered[s:e] = True
                mark_peak[(s, e)] = int(m)
        for s, e in spans:
            pk = mark_peak.get((s, e), s + int(d[s:e].argmax()))
            ep = make_ep(s, e, "novel", pk, 0, raw=(s, e) in mark_peak)
            if ep["id"] not in applied:
                novel_eps.append(ep)

    clusters = []
    if len(novel_eps) >= mc["min_cluster_size"]:
        Z = scaler.transform(np.array([e["_X"] for e in novel_eps]))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            lab = HDBSCAN(min_cluster_size=int(mc["min_cluster_size"]), min_samples=2,
                          allow_single_cluster=True).fit_predict(Z)
        for c in set(lab) - {-1}:   # 묶음 중심에서 유난히 먼 것은 빼요 (다른 것이 섞여 들어 순서를 흐리지 않게)
            m = np.where(lab == c)[0]
            dist = np.linalg.norm(Z[m] - np.median(Z[m], 0), axis=1)
            lab[m[dist > 3 * max(np.median(dist), 1e-6)]] = -1
            if (lab == c).sum() < 2:
                lab[lab == c] = -1
        D = pairwise_distances(Z)
        reach = {}
        for c in set(lab) - {-1}:
            m = np.where(lab == c)[0]
            reach[c] = (D[np.ix_(m, m)] + np.eye(len(m)) * 1e9).min(1).max() * 1.25
        for i in np.where(lab == -1)[0]:
            best = None
            for c, r in reach.items():
                dmin = D[i, lab == c].min()
                if dmin <= r and (best is None or dmin < best[1]):
                    best = (c, dmin)
            if best:
                lab[i] = best[0]
        for c in sorted(set(lab) - {-1}):
            eps = [e for e, l in zip(novel_eps, lab) if l == c]
            clusters.append({"episodes": eps, "marked": sum(e["marked"] for e in eps)})
        lone_marked = [e for e, l in zip(novel_eps, lab) if l == -1 and e["marked"]]
    else:
        lone_marked = [e for e in novel_eps if e["marked"]]
    for e in lone_marked:
        clusters.append({"episodes": [e], "marked": 1})
    clusters = cluster_order(clusters, hours, float(mc["per_hour_cap"]))[:int(mc["max_clusters"])]
    for i, c in enumerate(clusters):
        c["id"] = i
        c.pop("score", None)

    sections = [{"label": l, "items": select_candidates(label_eps[l], int(mc["max_per_label"]))} for l in dets.labels]
    for sec in sections:
        for e in sec["items"]:
            e.pop("_X", None)
    for c in clusters:
        for e in c["episodes"]:
            e.pop("_X", None)

    all_labels = []
    for l in [x["name"] for x in cfg["labels"]] + dets.labels:
        if l not in all_labels and l != "other":
            all_labels.append(l)
    review_id = time.strftime("%Y%m%d_%H%M%S")
    data = {"review_id": review_id, "sessions": [s.name for s in all_sess], "minutes": round(total_sec / 60, 1),
            "label_sections": sections, "clusters": clusters, "all_labels": all_labels}
    paths.MINE_DIR.mkdir(parents=True, exist_ok=True)
    out = paths.MINE_DIR / f"review_{review_id}.html"
    html = paths.TEMPLATE_PATH.read_text(encoding="utf-8").replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out.write_text(html, encoding="utf-8")

    log(f"방송 {len(all_sess)}개, {total_sec / 60:.1f}분 분석")
    for sec in sections:
        log(f"  {sec['label']:>16}: 후보 {len(label_eps[sec['label']])}개 중 {len(sec['items'])}개 표시")
    log(f"  {'새 패턴':>14}: 이상 구간 {len(novel_eps)}개 → 패턴 {len(clusters)}개")
    log(f"  (뺀 것: 얼굴 놓침 앞뒤 {stats['lost']:.0f}초, 머리 크게 움직임 {stats['head']:.0f}초, "
        f"평소 얼굴 {stats['common']:.0f}초, 너무 긴 구간 {stats['long']}개)")
    log(f"\n검토 페이지 → {out}")
    log("브라우저에서 ✓/✗를 고르고 [결과 저장]을 누른 뒤, 저장된 review.json을 [검토 결과 반영]으로 넣으세요.")
    if open_browser:
        try:
            import webbrowser
            webbrowser.open(out.resolve().as_uri())
        except Exception:
            pass
    return out


def next_free_key(cfg):
    return free_key(l["key"] for l in cfg["labels"])


def apply_review(cfg, path):
    path = Path(path)
    if not path.exists():
        raise AppError(f"파일이 없어요: {path}")
    review = json.loads(path.read_text(encoding="utf-8"))
    applied = load_applied()
    done = set(applied["ids"])
    migrate_old_csv()
    paths.SRC_DIR.mkdir(parents=True, exist_ok=True)
    names = samples_header_names()
    if names is None:
        raise AppError("학습 데이터(samples.csv)가 없어요. 먼저 표정 녹화를 하세요.")
    next_seg = 1
    with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            next_seg = max(next_seg, int(row["segment"]) + 1)
    cache, counts, skipped, unlike = {}, {}, 0, 0
    extra_before = float(cfg["input"].get("vbridger_still_sec", 1.0)) if paths.SOURCE == "vbridger" else 0.0
    with open(paths.DATA_PATH, "a", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        for d in review["decisions"]:
            if d["id"] in done:
                skipped += 1
                continue
            sess = paths.STREAMS_DIR / d["session"]
            if not (sess / "frames.csv").exists():
                log(f"[경고] 방송 녹화를 찾을 수 없어 건너뜀: {d['session']}")
                continue
            if d["session"] not in cache:
                cache[d["session"]] = None
                if unlike_names(sess, names):
                    unlike += 1
                    log(f"[경고] 예전 버전이나 다른 VBridger 설정으로 녹화한 방송이라 건너뜀: {d['session']}")
                else:
                    F, face, _, t = load_stream(sess, names)
                    cache[d["session"]] = (F, usable_mask(F, face, t, cfg["mine"], extra_before))   # 얼굴 놓침 앞뒤는 빼요
            if cache[d["session"]] is None:
                continue
            F, ok = cache[d["session"]]
            n = 0
            for i in range(d["start"], min(d["end"], len(F))):
                if ok[i]:
                    wr.writerow([d["label"], next_seg] + [f"{v:.5f}" for v in F[i]])
                    n += 1
            next_seg += 1
            counts[d["label"]] = counts.get(d["label"], 0) + n
            done.add(d["id"])

    if unlike and not counts:
        raise AppError("검토한 방송은 예전 버전이나 다른 VBridger 설정으로 녹화한 거라 학습 데이터에 넣지 않았어요.\n"
                       "방송 녹화를 새로 하고 후보를 다시 찾아 주세요.")

    known = {l["name"] for l in cfg["labels"]}
    added = []
    for lab in counts:
        if lab not in known and lab != "other":
            k = next_free_key(cfg)
            cfg["labels"].append({"key": k, "name": lab, "group": "face"})
            added.append((lab, k))
    if added:
        save_config(cfg)
    applied["ids"] = sorted(done)
    applied["reviews"].append({"file": str(path), "review": review.get("review"),
                               "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    paths.MINE_DIR.mkdir(parents=True, exist_ok=True)
    paths.APPLIED_PATH.write_text(json.dumps(applied, ensure_ascii=False), encoding="utf-8")
    log("학습 데이터에 추가된 프레임 수:")
    for lab, n in sorted(counts.items()):
        log(f"  {lab:>16}: +{n}" + (" (반례: 아무 표정도 아님)" if lab == "other" else ""))
    if skipped:
        log(f"  (이미 반영된 {skipped}개는 건너뜀)")
    for lab, k in added:
        log(f"[안내] 새 레이블 '{lab}'을 설정에 추가했어요 (key {k}). 켤 표정/핫키(action)를 지정해야 발동돼요.")
    log("이제 [학습]을 다시 하세요.")
    return counts, added
