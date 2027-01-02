# 테스트

웹캠·VTS 없이 돌아가는 테스트예요. 가짜 입력(`FakeSource`)과 가짜 VTube Studio 서버(`mock_vts.py`)를 써요.

```bash
pip install websockets          # 가짜 VTS 서버용
python tests/test_webcam_live.py   # v4 데이터 이전 → 학습 → 실시간 + 수동 조작 양보 (먼저 실행)
python tests/test_vts_source.py    # VTS 트래킹 입력으로 녹화 → 학습 → 실행, 표정 on/off 전환
python tests/test_commands.py      # 모두 끄기·일시정지·단축키 겹침 경고
python tests/test_mine_v5.py       # 방송 후보 찾기·새 패턴·반영
python tests/test_mine_filters.py  # 끊김 앞뒤 버리기·평소 얼굴 빼기·패턴 순서·머리 필터·긴 구간·새로움 기준
python tests/test_timing.py        # 초 단위 통일(수신 속도가 달라도 같은 시각에 켜짐)·표정별 기준·쿨다운·이전 config/모델 이전
python tests/test_gui.py           # GUI 각 탭 화면 (/tmp/gui_*.png)
python tests/test_wizard.py        # 처음 설정 마법사 전체 흐름 (/tmp/wiz_*.png)
python tests/test_wizard_main.py   # 첫 실행 시 마법사 자동 열기 → 테스트 시작 (test_wizard 다음에)
python tests/test_editor.py        # 표정·움직임 탭 편집·저장 (test_wizard 다음에, /tmp/ed_*.png)
xvfb-run -a python tests/test_hotkeys.py   # 전역 단축키 (리눅스는 가상 디스플레이 필요)
python tests/test_vbridger.py      # VBridger 입력: VTS 기본 얼굴 값 + 커스텀 입력·정규화·값 움직임으로 얼굴 판단(VBridger가 꺼지면 VTS 카메라의 얼굴은 안 씀)·녹화 → 학습 → 실행
python tests/test_vbridger_old.py  # 0.9.8까지의 VBridger 녹화: 따로 두고 다시 녹화 안내, 예전 모델은 계속 사용, 예전·다른 설정의 방송은 후보 찾기에서 빼기
python tests/test_vbridger_change.py  # VBridger 설정을 바꿨을 때: 녹화를 따로 두고 바로 새로 녹화, 되돌리면 다시 씀, 다시 연결하는 1초는 기다리기 (1분쯤)
python tests/test_wizard_vbridger.py  # 마법사가 VBridger를 알아보고 골라 두는지, 꺼져 있으면(이름만 남음) 안 골라 두는지
python tests/test_plugin_ids.py    # 플러그인 이름 규칙(3~32자), 이전 기본값 "me" 자동 수정
python tests/test_adapt.py         # 웹캠 전용 값 → VTS/VBridger 값 자동 변환, 웹캠 선택지 숨김
python tests/test_encoding.py      # 영어 윈도우처럼 한글을 못 쓰는 출력에서도 멈추지 않는지
python tests/test_status.py        # 상태 표시·문제 보고 정보·로그 파일·쉬운 오류 문구 (test_wizard 다음에)
python tests/test_shutdown.py      # 종료할 때 백그라운드 작업이 남아 있어도 강제 종료되지 않는지
python tests/test_early_log.py     # 로그 창이 생기기 전 로그·로그 창 오류로 프로그램이 죽지 않는지
python tests/test_theme.py         # 화면 테마(밝게/어둡게) 전환·저장, GUI 코드에 색을 직접 적지 않았는지
python tests/test_layout.py        # 탭 순서, 녹화·학습/방송 묶음, 로그 접기, "다음 할 일" 안내 (학습까지 해서 1분쯤)
python tests/test_friendly.py      # 학습 결과 판정(좋아요/괜찮아요/더 녹화), 설정 바로 저장, 빈 화면 안내
python tests/test_run_options.py   # 실행 옵션: [표정 켜고 끄기] 하나로(시작 전·실행 중·단축키), [★ 표시]는 방송 녹화 중에만 (test_webcam_live 다음에)
python tests/test_practice.py     # 연습 → [실제로 실행하기], 방송 중 안내, 어느 탭에서든 [시작/정지], 바꾼 설정으로 시작
python tests/test_vts_ping.py     # VTS가 연결 확인 신호(ping)를 보내도 감지가 멈추지 않는지
python tests/test_mini.py          # 방송용 작은 창·트레이: 기본 꺼짐, 켜면 실행 상태를 따라가고 버튼이 동작하는지, 긴 글이 안 잘리는지
python tests/test_glyph.py         # 얼굴 스켈레톤 그림: 값에 따른 모양, 썸네일 크기, 얼굴 없음, 테마 색
python tests/test_record_drop.py   # 녹화 중 입력이 끊겨도 녹화 화면이 멈추지 않고, 다시 켜면 이어서 녹화되는지
python tests/test_rename_swap.py   # 표정 이름 맞바꾸기에도 녹화가 안 섞이는지, 표정이 32개를 넘어도 키가 겹치지 않는지
python tests/test_obs.py           # OBS 화면: 인증·스크린샷, 녹화·방송 녹화 화면, 꺼짐/복구, 느릴 때 간격, 비밀번호 저장 (가짜 OBS: mock_obs.py)
```
윈도우에서는 저장소 폴더에 테스트용 가상환경을 따로 만들어 쓰면 편해요 (`.venv-test`, git에는 안 올라가요):
```
py -3.13 -m venv .venv-test
.venv-test\Scripts\python -m pip install -r requirements.txt websockets
```
윈도우에서는 저장소 폴더에 테스트용 가상환경을 따로 만들어 쓰면 편해요 (`.venv-test`, git에는 안 올라가요):
```
py -3.13 -m venv .venv-test
.venv-test\Scripts\python -m pip install -r requirements.txt websockets
```
테스트 데이터는 `/tmp/app_webcam`, `/tmp/app_vts`, `/tmp/app_vbridger`, `/tmp/app_minef`, `/tmp/app_timing`에 만들어져요.

가짜 VTS의 8001 포트나 같은 `app_…` 폴더를 쓰는 테스트끼리는 동시에 돌리지 마세요. 나머지는 여러 개를 한꺼번에 돌려도 돼요.
