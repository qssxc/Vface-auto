"""학습 데이터 파일 (samples.csv): 읽기·개수·지우기·이름 바꾸기."""
import csv

from . import paths
from .inputs.vbridger import gone_names, has_face_values
from .logs import AppError, log


# ----------------------------------------------------------------------------
# 학습 데이터 파일: label, segment, 입력값들 (헤더에 입력값 이름이 들어가요)
# ----------------------------------------------------------------------------
def samples_header_names(path=None):
    path = path or paths.DATA_PATH
    if not path or not path.exists():
        return None
    with open(path, newline="", encoding="utf-8") as f:
        head = next(csv.reader(f), None)
    if not head:
        return None
    return head[2:] if head[:2] == ["label", "segment"] else head[1:]


def recorded_names():
    """녹화에 저장된 입력값 이름들. 녹화가 한 줄도 없으면 None (그때는 지금 입력의 값으로 새로 정해요)."""
    return samples_header_names() if sample_counts() else None


def migrate_old_csv():
    """v1 형식(segment 열 없음)이면 같은 레이블이 연속된 구간을 segment로 변환."""
    if not paths.DATA_PATH.exists():
        return
    with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0][:2] == ["label", "segment"]:
        return
    seg, prev, out = 0, None, [["label", "segment"] + rows[0][1:]]
    for r in rows[1:]:
        if r[0] != prev:
            seg, prev = seg + 1, r[0]
        out.append([r[0], str(seg)] + r[1:])
    with open(paths.DATA_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(out)
    log("[안내] 기존 녹화 데이터를 새 형식으로 변환했어요.")


# VBridger 녹화는 저장된 값 이름이 지금과 크게 다르면 이어 쓸 수 없어요. 지우지 않고 samples_old….csv로 따로 둬요.
#   · 0.9.8까지의 녹화: 웃음·눈·눈썹·고개 값이 없어요 → set_aside_old_vbridger (데이터 폴더를 고를 때)
#   · VBridger 설정을 바꿈: 커스텀 값의 이름이 달라져요 → sessions.open_to_record (녹화 입력을 켤 때)
def old_samples_files():
    """따로 둔 예전 VBridger 녹화 파일들."""
    return sorted(paths.SRC_DIR.glob("samples_old*.csv")) if paths.SRC_DIR and paths.SRC_DIR.exists() else []


def _move(src, dst=None):
    """녹화 파일을 옮겨요 (dst가 없으면 지워요). 다른 프로그램이 열고 있으면 무엇을 하면 되는지 알려 줘요."""
    try:
        src.rename(dst) if dst else src.unlink()
    except OSError as e:
        log(f"[경고] {src.name}: {e}")
        raise AppError(f"녹화 파일({src.name})을 옮기지 못했어요.\n엑셀처럼 이 파일을 연 프로그램을 닫고 다시 해 주세요.")


def put_samples_aside():
    """지금 녹화 파일을 samples_old….csv로 이름만 바꿔 둬요. 반환: 새 이름 (녹화가 한 줄도 없는 파일이면 그냥 지우고 "")"""
    if not paths.DATA_PATH.exists():
        return ""
    if not sample_counts():
        _move(paths.DATA_PATH)
        return ""
    dst, i = paths.SRC_DIR / "samples_old.csv", 2
    while dst.exists():
        dst, i = paths.SRC_DIR / f"samples_old{i}.csv", i + 1
    _move(paths.DATA_PATH, dst)
    return dst.name


def take_samples_back(have, base):
    """따로 둔 녹화 중 지금 VBridger 값(have)과 맞는 것이 있으면 다시 samples.csv로 써요 (설정을 되돌렸을 때).
    반환: 되돌린 파일 이름 (없으면 "")"""
    fits = {}
    for p in old_samples_files():
        names = samples_header_names(p) or []
        if has_face_values(names) and not gone_names(names, have, base):
            fits[p] = sum(n not in have for n in names)
    if not fits or paths.DATA_PATH.exists():
        return ""
    best = min(fits, key=fits.get)
    _move(best, paths.DATA_PATH)
    return best.name


def rerecord_reason():
    """녹화는 없고 따로 둔 VBridger 녹화만 있으면 그 까닭: "changed"(VBridger 설정이 바뀜) · "old"(0.9.8까지의 녹화). 아니면 None"""
    files = old_samples_files() if paths.SOURCE == "vbridger" else []
    if not files or sample_counts():
        return None
    return "changed" if any(has_face_values(samples_header_names(p) or []) for p in files) else "old"


def set_aside_old_vbridger():
    """0.9.8까지의 VBridger 녹화에는 웃음·눈·눈썹·고개 값이 없어요(커스텀 값만 저장). 새 녹화와 섞으면 그 값들을 계속
    못 배우니까, 지우지 않고 이름만 바꿔 두고 새로 녹화하게 해요. 학습해 둔 모델은 다시 학습할 때까지 그대로 써요."""
    if paths.SOURCE != "vbridger":
        return
    names = samples_header_names()
    if not names or has_face_values(names):
        return
    try:
        aside = put_samples_aside()
    except AppError as e:      # 다음에 켤 때 다시 해 봐요
        log("[경고] 예전 VBridger " + " ".join(str(e).split()))
        return
    if aside:
        log("[안내] 이제 VBridger의 웃음·눈·눈썹·고개 값도 배워요. 예전 녹화에는 이 값이 없어서 다시 녹화해야 해요. "
            f"(예전 녹화는 {aside}에 그대로 있고, 다시 학습할 때까지는 지금 모델을 계속 써요)")


def load_segments():
    """([(label, frames ndarray), ...], 입력값 이름들) 녹화 순서대로."""
    import numpy as np
    if not sample_counts():
        raise AppError("녹화 데이터가 없어요. 먼저 [표정 녹화]를 하세요.")
    migrate_old_csv()
    names = samples_header_names()
    segs, order = {}, []
    with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["label"], row["segment"])
            if key not in segs:
                segs[key] = []
                order.append(key)
            segs[key].append([float(row[n]) for n in names])
    return [(k[0], np.array(segs[k])) for k in order], names


def delete_samples(labels):
    """samples.csv에서 해당 레이블 행을 지워요 (다시 녹화·정리용). 반환: 지운 행 수"""
    labels = set(labels)
    if not labels or not paths.DATA_PATH or not paths.DATA_PATH.exists():
        return 0
    migrate_old_csv()
    with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    keep = [rows[0]] + [r for r in rows[1:] if r and r[0] not in labels]
    removed = len(rows) - len(keep)
    with open(paths.DATA_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(keep)
    return removed


def _rename_labels(path, mapping):
    """녹화 파일 하나의 레이블 이름을 바꿔요. 반환: 바꾼 행 수"""
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    hits = [r for r in rows[1:] if r and r[0] in mapping]
    for r in hits:
        r[0] = mapping[r[0]]
    if hits:
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
    return len(hits)


def rename_samples(old, new=None):
    """레이블 이름을 바꾸면 녹화 데이터의 이름도 같이 바꿔요.
    rename_samples("a", "b") 또는 rename_samples({"a": "b", "b": "a"}).
    여러 이름은 한 번에 바꿔요 (하나씩 바꾸면 맞바꾼 두 표정의 녹화가 한 이름으로 합쳐져요).
    따로 둔 VBridger 녹화도 나중에 다시 쓸 수 있으니 같이 바꿔요."""
    mapping = dict(old) if isinstance(old, dict) else {old: new}
    mapping = {a: b for a, b in mapping.items() if a != b}
    if not mapping or not paths.DATA_PATH:
        return 0
    for p in old_samples_files():
        try:
            _rename_labels(p, mapping)
        except OSError as e:
            log(f"[경고] 따로 둔 녹화({p.name})의 표정 이름은 바꾸지 못했어요: {e}")
    return _rename_labels(paths.DATA_PATH, mapping) if paths.DATA_PATH.exists() else 0


def sample_counts():
    counts = {}
    if paths.DATA_PATH and paths.DATA_PATH.exists():
        with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                if row:
                    counts[row[0]] = counts.get(row[0], 0) + 1
    return counts
