"""학습 데이터 파일 (samples.csv): 읽기·개수·지우기·이름 바꾸기."""
import csv

from . import paths
from .logs import AppError, log


# ----------------------------------------------------------------------------
# 학습 데이터 파일: label, segment, 입력값들 (헤더에 입력값 이름이 들어가요)
# ----------------------------------------------------------------------------
def samples_header_names():
    if not paths.DATA_PATH or not paths.DATA_PATH.exists():
        return None
    with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
        head = next(csv.reader(f), None)
    if not head:
        return None
    return head[2:] if head[:2] == ["label", "segment"] else head[1:]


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


def load_segments():
    """([(label, frames ndarray), ...], 입력값 이름들) 녹화 순서대로."""
    import numpy as np
    if not paths.DATA_PATH.exists():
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


def rename_samples(old, new=None):
    """레이블 이름을 바꾸면 녹화 데이터의 이름도 같이 바꿔요.
    rename_samples("a", "b") 또는 rename_samples({"a": "b", "b": "a"}).
    여러 이름은 한 번에 바꿔요 (하나씩 바꾸면 맞바꾼 두 표정의 녹화가 한 이름으로 합쳐져요)."""
    mapping = dict(old) if isinstance(old, dict) else {old: new}
    mapping = {a: b for a, b in mapping.items() if a != b}
    if not mapping or not paths.DATA_PATH or not paths.DATA_PATH.exists():
        return 0
    with open(paths.DATA_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    n = 0
    for r in rows[1:]:
        if r and r[0] in mapping:
            r[0] = mapping[r[0]]; n += 1
    with open(paths.DATA_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return n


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
