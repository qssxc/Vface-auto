#!/usr/bin/env python3
"""
VTS Auto Expression v5 — 명령줄(CLI) 버전.  GUI는 vts_auto_gui.py (또는 VTSAutoExpression.exe)

  python vts_auto_expr.py record                 # 표정 녹화 (숫자키: 시작, SPACE: 멈춤, q: 종료)
  python vts_auto_expr.py train                  # 학습
  python vts_auto_expr.py run [--dry-run] [--params-only] [--log]
  python vts_auto_expr.py stream-record          # 레이블 없이 방송 녹화
  python vts_auto_expr.py mine [--apply review.json]
  python vts_auto_expr.py list                   # VTS 핫키·표정·입력값 목록
  python vts_auto_expr.py selftest               # 설치(패키징) 점검
입력 소스는 config.json의 "input": {"source": "webcam" | "vts" | "vbridger"} 로 고르거나 --source 로 덮어써요.
"""
import argparse
import os
import sys
from pathlib import Path

import vts_core as core
from vts_core import AppError, log


def put_text(cv2, img, text, y, color=(255, 255, 255), scale=0.55, x=10):
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def _loop(session, title, draw, keys):
    """세션을 한 프레임씩 돌리면서 OpenCV 창에 그려요. keys: {키: 함수}"""
    import cv2
    try:
        while True:
            snap = session.step()
            if snap is None:
                log("[안내] 입력이 끝났어요.")
                break
            img = snap["image"].copy()
            draw(cv2, img, snap)
            cv2.imshow(title, img)
            k = cv2.waitKey(1) & 0xFF
            if k in (ord("q"), 27):
                break
            if k != 255 and chr(k) in keys:
                keys[chr(k)]()
    except KeyboardInterrupt:
        pass
    finally:
        session.close()
        cv2.destroyAllWindows()


def cmd_record(cfg, args):
    s = core.RecordSession(cfg)
    log("숫자키: 그 표정 녹화 시작 | SPACE: 멈춤 | q/ESC: 종료")

    def draw(cv2, img, snap):
        y = 22
        if not snap["face"]:
            put_text(cv2, img, "NO FACE", y, (0, 0, 255)); y += 24
        if snap["recording"]:
            cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1), (0, 0, 255), 6)
            put_text(cv2, img, f"REC: {snap['recording']}  (SPACE = stop)", y, (0, 0, 255), 0.7); y += 28
        for key, name in s.labels.items():
            put_text(cv2, img, f"[{key}] {name}: {snap['counts'].get(name, 0)}", y,
                     (0, 255, 255) if name == snap["recording"] else (255, 255, 255)); y += 22

    keys = {k: (lambda n=n: s.start(n)) for k, n in s.labels.items()}
    keys[" "] = s.stop
    _loop(s, "VTS Auto Expression - record", draw, keys)
    log("저장된 샘플 수:")
    for name, c in s.counts.items():
        log(f"  {name:>16}: {c}")


def draw_run(cv2, img, snap):
    y = 22
    act = snap["active"]
    status = "PAUSED" if snap["paused"] else (f"ACTIVE: {', '.join(act) or '-'}" if snap["triggers_on"] else "PARAMS ONLY")
    put_text(cv2, img, status, y, (0, 165, 255) if snap["paused"] else (0, 255, 0), 0.7); y += 26
    if snap["blocked"]:
        put_text(cv2, img, "MANUAL: " + ", ".join(f"{g} {t:.0f}s" for g, t in snap["blocked"].items()), y, (0, 200, 255)); y += 22
    if not snap["face"]:
        put_text(cv2, img, "NO FACE", y, (0, 0, 255)); y += 22
    th_x = 150 + int(snap["on_threshold"] * 200)
    shown = set()
    for g, members in snap["groups"].items():
        put_text(cv2, img, f"[{g}]", y, (180, 180, 180), 0.45); y += 18
        for c in members:
            shown.add(c)
            p = snap["trigger_probs"][c]
            color = (0, 255, 255) if c in act else (255, 255, 255)
            cv2.rectangle(img, (150, y - 12), (150 + int(p * 200), y + 2), color, -1)
            cv2.line(img, (th_x, y - 14), (th_x, y + 4), (0, 0, 255), 1)
            put_text(cv2, img, c[:14], y, color, 0.5); y += 20
    rest = [l for l in snap["probs"] if l not in shown]
    if rest:
        put_text(cv2, img, "[drivers]", y, (180, 180, 180), 0.45); y += 18
        for c in rest:
            cv2.rectangle(img, (150, y - 12), (150 + int(snap["probs"][c] * 200), y + 2), (255, 200, 120), -1)
            put_text(cv2, img, c[:14], y, (255, 200, 120), 0.5); y += 20
    if snap["values"]:
        put_text(cv2, img, "[params]", y, (180, 180, 180), 0.45); y += 18
        for pname, v in snap["values"].items():
            lo, hi, dv = snap["pranges"][pname]
            span = max(abs(hi - dv), abs(lo - dv), 1e-6)
            x = 250 + int((v - dv) / span * 100)
            cv2.line(img, (250, y - 12), (250, y + 2), (120, 120, 120), 1)
            cv2.rectangle(img, (min(250, x), y - 10), (max(250, x), y), (120, 255, 120), -1)
            put_text(cv2, img, f"{pname[:14]} {v:+.1f}", y, (120, 255, 120), 0.45); y += 20


def cmd_run(cfg, args):
    s = core.LiveSession(cfg, dry_run=args.dry_run, params_only=args.params_only, log_stream=args.log)
    log("창 단축키 → p: 일시정지 | x: 모두 끄기 | t: 표정 on/off 전환 | m: 표시 | q/ESC: 종료")
    keys = {"p": lambda: s.command("pause"), "x": lambda: s.command("release_all"),
            "t": lambda: s.command("toggle_triggers"), "m": lambda: s.command("mark")}
    _loop(s, "VTS Auto Expression - run", draw_run, keys)


def cmd_stream_record(cfg, args):
    s = core.StreamSession(cfg)
    if args.no_preview:
        log("방송 녹화 중 (미리보기 없음) | Ctrl+C: 종료")
        try:
            while s.step() is not None:
                pass
        except KeyboardInterrupt:
            pass
        finally:
            s.close()
        return
    log("방송 녹화 중 | m: 표시 | q/ESC: 종료")

    def draw(cv2, img, snap):
        put_text(cv2, img, f"REC {snap['minutes']:.1f} min   marks: {snap['marks']}", 20, (0, 0, 255))
        if not snap["face"]:
            put_text(cv2, img, "NO FACE", 42, (0, 0, 255))

    _loop(s, "VTS Auto Expression - stream", draw, {"m": lambda: s.command("mark")})


def cmd_mine(cfg, args):
    if args.apply:
        core.apply_review(cfg, args.apply)
    else:
        core.mine(cfg, sessions=args.session, open_browser=not args.no_open)


def cmd_list(cfg, args):
    hk, ex, inputs = core.list_vts(cfg)
    log("\n[핫키]  (action.type = \"hotkey\", action.name에 사용)")
    for h in hk:
        log(f"  - {h['name']:<24} type={h.get('type', '')}")
    log("\n[표정 파일]  (action.type = \"expression\", action.file에 사용)")
    for e in ex:
        log(f"  - {e['file']:<32} ({e.get('name', '')}){'  [켜짐]' if e.get('active') else ''}")
    log("\n[VBridger 입력값]  (지금 입력에서 학습에 쓰이는 값, motions의 \"in:이름\")" if core.SOURCE == "vbridger" else
        "\n[VTS 입력값]  (input.source = \"vts\"일 때 학습에 쓰이는 값, motions의 \"in:이름\")")
    log("  " + ", ".join(inputs))


def cmd_selftest(cfg, args):
    """패키징된 exe에서 필요한 모듈이 다 들어갔는지 점검."""
    import importlib
    ok = True
    for m in ["numpy", "cv2", "sklearn.ensemble", "sklearn.cluster", "sklearn.neighbors", "joblib",
              "websocket", "mediapipe", "mediapipe.tasks.python.vision", "pynput.keyboard"]:
        try:
            importlib.import_module(m)
            log(f"  OK   {m}")
        except Exception as e:
            ok = False
            log(f"  FAIL {m}: {e}")
    from vface import winlibs
    for name, st in winlibs.preload():
        if st != "OK":
            log(f"  주의 DLL {name}: {st}")
    if core.FROZEN and os.name == "nt":
        libs = list(core.RES_DIR.glob("sklearn/.libs/*.dll")) + list(core.RES_DIR.glob("scikit_learn.libs/*.dll"))
        log("  " + ("OK  " if libs else "FAIL") + " 학습 라이브러리 DLL: " + (", ".join(p.name for p in libs) or "없음"))
        ok = ok and bool(libs)
    try:
        import numpy as np
        X = np.random.rand(200, 10); y = np.array(["a", "b"] * 100)
        d = core.MultiDetector(X, y, ["a"])
        d.proba(X[:1])
        log("  OK   학습/예측")
    except Exception as e:
        ok = False
        log(f"  FAIL 학습/예측: {e}")
    try:  # MediaPipe 엔진(C 라이브러리)이 실제로 올라오는지
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        if core.FACE_MODEL_PATH.exists():
            import mediapipe as mp
            import numpy as np
            lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(core.FACE_MODEL_PATH)),
                output_face_blendshapes=True, num_faces=1))
            lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((64, 64, 3), np.uint8)))
            lm.close()
            log("  OK   MediaPipe 얼굴 인식 엔진")
        else:
            try:
                vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
                    base_options=mp_python.BaseOptions(model_asset_path=str(core.DATA_ROOT / "__none__.task"))))
            except Exception as e:
                if "load" in str(e).lower() or "open" in str(e).lower() or "file" in str(e).lower() or "exist" in str(e).lower():
                    log("  OK   MediaPipe 엔진 로드 (얼굴 모델 파일은 첫 웹캠 실행 때 자동으로 받아요)")
                else:
                    raise
    except Exception as e:
        ok = False
        log(f"  FAIL MediaPipe 엔진: {e}")
    log(f"  템플릿: {'OK' if core.TEMPLATE_PATH.exists() else 'FAIL'} {core.TEMPLATE_PATH}")
    try:  # GUI가 쓰는 Qt 화면 부품이 들어갔는지
        import PySide6
        plat = Path(PySide6.__file__).parent / "plugins" / "platforms"
        if not plat.exists():
            plat = Path(PySide6.__file__).parent / "Qt" / "plugins" / "platforms"
        found = sorted(p.name for p in plat.glob("*")) if plat.exists() else []
        log(f"  Qt 화면 부품: {', '.join(found) or '없음'}")
        need = "qwindows" if sys.platform == "win32" else ("qcocoa" if sys.platform == "darwin" else "qxcb")
        if not any(need in f for f in found):
            ok = False
            log(f"  FAIL Qt 화면 부품 {need}이 없어요")
    except Exception as e:
        ok = False
        log(f"  FAIL PySide6: {e}")
    ok = ok and core.TEMPLATE_PATH.exists()
    log("SELFTEST " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def cmd_gui(cfg, args):
    import vts_auto_gui
    return vts_auto_gui.main()


def main(argv=None):
    import multiprocessing
    multiprocessing.freeze_support()
    core.fix_console_encoding()
    ap = argparse.ArgumentParser(description=f"VTS Auto Expression v{core.APP_VERSION}")
    ap.add_argument("--source", choices=list(core.SOURCES), help="입력 소스 덮어쓰기 (webcam / vts / vbridger)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("record", help="표정 녹화")
    sub.add_parser("train", help="학습")
    r = sub.add_parser("run", help="실시간 감지 + VTS 연동")
    r.add_argument("--dry-run", action="store_true", help="VTS 제어 없이 감지만 테스트")
    r.add_argument("--params-only", action="store_true", help="표정 on/off 없이 파라미터만")
    r.add_argument("--log", action="store_true", help="방송 녹화도 같이 저장")
    sr = sub.add_parser("stream-record", help="레이블 없이 방송 녹화")
    sr.add_argument("--no-preview", action="store_true")
    mn = sub.add_parser("mine", help="방송에서 후보·새 패턴 찾기 → 검토 페이지")
    mn.add_argument("--apply", metavar="REVIEW_JSON")
    mn.add_argument("--session", nargs="*")
    mn.add_argument("--no-open", action="store_true")
    sub.add_parser("list", help="VTS 핫키·표정·입력값 목록")
    sub.add_parser("selftest", help="설치 점검")
    sub.add_parser("gui", help="GUI 열기")
    args = ap.parse_args(argv)
    try:
        core.enable_file_log()
        cfg = core.load_config()
        if args.source:
            cfg["input"]["source"] = args.source
            core.use_source(args.source)
        fn = {"record": cmd_record, "train": lambda c, a: core.train_model(c), "run": cmd_run,
              "stream-record": cmd_stream_record, "mine": cmd_mine, "list": cmd_list,
              "selftest": cmd_selftest, "gui": cmd_gui}[args.cmd]
        rc = fn(cfg, args)
        return rc if isinstance(rc, int) else 0
    except AppError as e:
        try:
            print(f"[오류] {e}", file=sys.stderr)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
