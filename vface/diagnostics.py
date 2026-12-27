"""문제 보고용 정보."""
from .inputs.vbridger import INPUT_SNAPSHOT
from .logs import recent_log
from .obs import OBS_STATE, load_password
from .paths import APP_VERSION, FROZEN
from .samples import old_samples_files, sample_counts
from .streams import list_sessions
from .training import load_model


def diagnostics(cfg, vts_state=None):
    """테스터가 문제를 보고할 때 붙여 넣을 정보. 얼굴 데이터·영상은 넣지 않아요."""
    import platform
    lines = [f"VTS Auto Expression v{APP_VERSION}" + (" (exe)" if FROZEN else " (python)"),
             f"OS: {platform.platform()}  |  Python {platform.python_version()}",
             f"입력: {cfg['input']['source']}  |  VTS 주소: {cfg['vts']['host']}:{cfg['vts']['port']}"]
    from . import winlibs
    bad = [(n, st) for n, st in winlibs.REPORT if st != "OK"]
    if bad:
        lines.append("DLL 문제: " + "; ".join(f"{n} {st}" for n, st in bad))
    if vts_state:
        lines.append("VTS 상태: " + ("연결됨 " + str(vts_state.get("version", "")) if vts_state.get("ok") else "연결 안 됨"))
    try:
        b = load_model()
        lines.append(f"모델: 표정 {len(b['detectors'].labels)}개 {b['detectors'].labels}, 입력값 {len(b['features'])}개")
    except Exception as e:
        lines.append(f"모델: 없음/사용 불가 ({str(e).splitlines()[0]})")
    lines.append(f"녹화: {sample_counts()}" + "".join(f"  · 따로 둠: {p.name}" for p in old_samples_files()))
    lines.append(f"방송 녹화: {len(list_sessions())}개")
    labels = [(l['name'], l.get('group'), (l.get('action') or {}).get('type') if isinstance(l.get('action'), dict) else
               ('여러 개' if l.get('action') else None)) for l in cfg['labels']]
    lines.append(f"표정 설정: {labels}")
    lines.append("표정별 기준 (켜짐/꺼짐/쿨다운초): " + ", ".join(
        f"{l['name']}={l.get('on_threshold')}/{l.get('off_threshold')}/{l.get('cooldown_sec')}"
        for l in cfg["labels"] if l.get("action")))
    lines.append(f"움직임: {[(m.get('param'), m.get('type'), m.get('driven_by')) for m in cfg.get('motions', [])]}")
    d = cfg["detection"]
    lines.append(f"감지: 켜짐 {d['on_threshold']} / 꺼짐 {d['off_threshold']} / 연속 {d['hold_sec']}초 / 유지 {d['min_active_sec']}  |  "
                 f"표정 on/off {'사용' if cfg.get('triggers_enabled', True) else '안 함'}  |  "
                 f"수동 양보 {'켬' if cfg['manual']['enabled'] else '끔'} {cfg['manual']['hold_sec']}초  |  "
                 f"단축키 {'켬' if cfg['hotkeys'].get('enabled', True) else '끔'}")
    oc = cfg.get("obs") or {}
    if oc.get("enabled"):   # 비밀번호는 넣지 않아요
        st = OBS_STATE
        lines.append(f"OBS 화면: 켬 · {oc.get('host')}:{oc.get('port')} · 소스 ‘{oc.get('source', '')}’ · "
                     f"비밀번호 {'있음' if load_password() else '없음'} · 실행 중에도 {'받음' if oc.get('use_in_run') else '안 받음'}"
                     + (f"  |  최근: {'연결됨' if st.get('connected') else '연결 안 됨'}, 평균 {st.get('avg_ms')}ms, "
                        f"간격 {st.get('interval')}초, {st.get('frames')}장" + (f", 오류: {st['error']}" if st.get("error") else "")
                        if st else ""))
    if INPUT_SNAPSHOT:
        sn = INPUT_SNAPSHOT
        lines.append(f"입력 확인 ({sn['source']}, {sn['time']}): VBridger가 보내는 중={sn.get('sending')}  값 움직임={sn.get('moving')}  "
                     f"VTS 얼굴 인식={sn.get('vts_found')}")
        lines.append(f"  얼굴 값 {len(sn['face'])}개 (VTS 기본 입력): " + ", ".join(f"{n}={v:.3g}" for n, v in sn["face"]))
        lines.append(f"  커스텀 입력 {len(sn['custom'])}개: " + ", ".join(f"{n}({by})" for n, by in sn["custom"][:20]))
        lines.append("  받은 값 (원래 값 → 0~1): " + ", ".join(
            f"{n}={raw:.3g}[{lo:g}~{hi:g}]→{v:.2f}" for n, raw, lo, hi, v in sn["values"][:12]))
    lines.append("")
    lines.append("----- 최근 로그 -----")
    lines += recent_log(200)
    return "\n".join(lines)
