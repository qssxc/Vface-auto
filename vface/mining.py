"""방송 녹화에서 표정 후보·새 패턴 찾기 → 검토 페이지 → 학습 데이터에 추가."""
import csv
import json
import random
import time
from pathlib import Path

from . import paths
from .config import save_config
from .features import window_features
from .logs import AppError, log
from .samples import load_segments, migrate_old_csv, samples_header_names
from .training import build_dataset, load_model


# ----------------------------------------------------------------------------
# 후보 찾기: mine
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


def face_runs(face):
    runs, s = [], None
    for i, v in enumerate(face):
        if v and s is None:
            s = i
        elif not v and s is not None:
            runs.append((s, i)); s = None
    if s is not None:
        runs.append((s, len(face)))
    return runs


def stream_window_features(F, face, w):
    import numpy as np
    X = np.zeros((len(F), F.shape[1] * 2))
    for s, e in face_runs(face):
        X[s:e] = window_features(F[s:e], w)
    return X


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


def mine(cfg, sessions=None, open_browser=True):
    """방송 녹화에서 후보·새 패턴을 찾아 검토 페이지를 만들어요. 반환: 페이지 경로."""
    import warnings
    import numpy as np
    from sklearn.cluster import HDBSCAN
    from sklearn.metrics import pairwise_distances
    from sklearn.neighbors import NearestNeighbors
    from sklearn.preprocessing import StandardScaler

    mc = cfg["mine"]
    bundle = load_model()
    dets, w, names = bundle["detectors"], bundle["window"], bundle["features"]
    all_sess = sorted(p for p in paths.STREAMS_DIR.glob("*") if (p / "frames.csv").exists()) if paths.STREAMS_DIR.exists() else []
    if sessions:
        all_sess = [p for p in all_sess if p.name in sessions]
    if not all_sess:
        raise AppError("방송 녹화가 없어요. 먼저 [방송 녹화]나 [실행 + 방송 녹화]로 녹화하세요.")
    applied = set(load_applied()["ids"])

    rng = random.Random(0)
    segs, _ = load_segments()
    tr = [(l, F[:int(len(F) * 0.8)]) for l, F in segs if len(F) >= 10]
    te = [(l, F[int(len(F) * 0.8):]) for l, F in segs if len(F) >= 10]
    Xk, _, _ = build_dataset(segs, cfg, w, False, rng, names)
    Xtr, _, _ = build_dataset(tr, cfg, w, False, rng, names)
    Xte, _, _ = build_dataset(te, cfg, w, False, rng, names)
    scaler = StandardScaler().fit(Xk)
    sub = lambda A, n: A[np.random.default_rng(0).choice(len(A), n, replace=False)] if len(A) > n else A
    nn_tr = NearestNeighbors(n_neighbors=1).fit(sub(scaler.transform(Xtr), 6000))
    held_d = nn_tr.kneighbors(sub(scaler.transform(Xte), 3000), 1)[0][:, 0]
    novelty_th = float(np.percentile(held_d, mc["novelty_percentile"])) * float(mc["novelty_scale"])
    nn = NearestNeighbors(n_neighbors=1).fit(sub(scaler.transform(Xk), 6000))

    label_eps = {l: [] for l in dets.labels}
    novel_eps = []
    total_sec = 0.0
    for sess in all_sess:
        F, face, mark, t = load_stream(sess, names)
        if not face.any():
            continue
        total_sec += t[-1] if len(t) else 0
        thumb_idx = sorted(int(p.stem) for p in (sess / "thumbs").glob("*.jpg"))
        rel = lambda i: f"../streams/{sess.name}/thumbs/{i}.jpg" if i != "" else ""
        X = stream_window_features(F, face, w)
        P = np.zeros((len(F), len(dets.labels)))
        P[face] = dets.proba(X[face])

        def make_ep(s, e, label, peak_i, peak, raw=False):
            # 시간 창은 실제보다 약 w/2 늦게 켜지고 꺼져요 → 실제 표정이 있던 프레임으로 당겨요
            if not raw:
                sh = w // 2
                s, e, peak_i = max(0, s - sh), max(1, e - sh), max(0, peak_i - sh)
                e = max(e, s + 1)
            return {"id": f"{sess.name}:{s}-{e}:{label}", "session": sess.name, "start": int(s), "end": int(e),
                    "label": label, "peak": round(float(peak), 3), "t0": float(t[s]), "t1": float(t[e - 1]),
                    "marked": bool(mark[s:e].any()),
                    "thumbs": [rel(i) for i in pick_thumbs(thumb_idx, s, peak_i, e)], "_X": np.median(X[s:e], 0)}

        for j, lab in enumerate(dets.labels):
            for s, e in find_episodes(P[:, j], mc["episode_on"], mc["episode_keep"], mc["min_frames"], mc["max_gap"]):
                pk = s + int(P[s:e, j].argmax())
                ep = make_ep(s, e, lab, pk, P[pk, j])
                if ep["id"] not in applied:
                    label_eps[lab].append(ep)

        idx = np.where(face)[0][::3]
        d = np.zeros(len(F))
        if len(idx):
            dd = nn.kneighbors(scaler.transform(X[idx]), 1)[0][:, 0]
            for k, i in enumerate(idx):
                d[i:i + 3] = dd[k]
        near_known = np.zeros(len(F), bool)
        for i in np.where(P.max(1) >= mc["episode_on"])[0]:
            near_known[max(0, i - w):i + w + 1] = True
        novel = (face & (d > novelty_th) & ~near_known).astype(float)
        spans = find_episodes(novel, 0.5, 0.5, mc["novel_min_frames"], mc["max_gap"])
        covered = np.zeros(len(F), bool)
        for s, e in spans:
            covered[s:e] = True
        for lab in label_eps:
            for ep in label_eps[lab]:
                if ep["session"] == sess.name:
                    covered[ep["start"]:ep["end"]] = True
        mark_peak = {}
        for m in np.where(mark & ~covered)[0]:
            s, e = max(0, m - 15), min(len(F), m + 45)
            if face[s:e].sum() >= mc["min_frames"]:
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
        for c in sorted(set(lab) - {-1}, key=lambda c: -(lab == c).sum()):
            eps = [e for e, l in zip(novel_eps, lab) if l == c]
            clusters.append({"episodes": eps, "marked": sum(e["marked"] for e in eps)})
        lone_marked = [e for e, l in zip(novel_eps, lab) if l == -1 and e["marked"]]
    else:
        lone_marked = [e for e in novel_eps if e["marked"]]
    for e in lone_marked:
        clusters.append({"episodes": [e], "marked": 1})
    clusters = clusters[:int(mc["max_clusters"])]
    for i, c in enumerate(clusters):
        c["id"] = i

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
    used = {str(l["key"]) for l in cfg["labels"]}
    for k in "0123456789abcdefghijklnortuvwxyz":  # m, p, q, s 는 다른 기능에서 쓰므로 제외
        if k not in used:
            return k
    return None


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
    cache, counts, skipped = {}, {}, 0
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
                cache[d["session"]] = load_stream(sess, names)
            F, face, _, _ = cache[d["session"]]
            n = 0
            for i in range(d["start"], min(d["end"], len(F))):
                if face[i]:
                    wr.writerow([d["label"], next_seg] + [f"{v:.5f}" for v in F[i]])
                    n += 1
            next_seg += 1
            counts[d["label"]] = counts.get(d["label"], 0) + n
            done.add(d["id"])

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
