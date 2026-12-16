# 인수인계 작업 일지 (HANDOFF)

이 문서는 개발 과정에서 부딪힌 까다로운 문제와 해결 방법, 앞으로 수정할 때 주의할 점을 기록합니다.
요약 안내는 [CLAUDE.md](CLAUDE.md)에 있습니다.

---

## 1. 개발 이력

| 단계 | 내용 |
|---|---|
| 1차 | 기본 프로그램: 폴더 스캔 → 자막 동반/단일 분류 → `압축완료` 저장, 하드/소프트서브, 인코딩 자동 판별, SMI 변환, 3가지 압축 프리셋, 진행률·취소·쉬운 오류 기록 |
| 2차 | UI 폰트(학교안심 그림일기), `후광`/`흐름` 테마, 하드서브 커스텀 폰트, 경과·남은 시간·완료 예정 시각 |
| 3차 | GitHub 배포: exe 실행 위치 대응, `.gitignore`, 라이선스 정리, PyInstaller 배포 zip, README, `--selftest` 점검 모드, v1.0.0 릴리즈 |

각 단계마다 더미 영상으로 엔진 자체 테스트(최종 60/60)와 GUI 테스트(최종 36/36)를 통과한 뒤 보고했습니다.

---

## 2. 까다로웠던 문제와 해결 방법

### 2-1. 한글 자막 인코딩 (`core.read_text_auto`)
- 한국 자막은 UTF-8, **CP949(EUC-KR)**, UTF-16이 섞여 있습니다. 판별 순서:
  UTF-8 BOM → UTF-16 BOM → (BOM 없는 UTF-16: 짝수 바이트에 0이 많음) → UTF-8 엄격 디코딩 → CP949 → CP949(손상 글자 대체).
- **UTF-8을 CP949보다 먼저** 시도해야 합니다. 반대로 하면 일부 UTF-8 파일이 CP949로 "성공"해서 글자가 깨집니다.
- 판별한 뒤 작업 폴더에 **항상 UTF-8로 다시 써서** FFmpeg에 넘깁니다(FFmpeg/libass는 UTF-8 기대).

### 2-2. SMI(SAMI) 자막 처리 (`core.smi_to_srt`)
- FFmpeg의 SAMI 지원이 불안정해서 **직접 SRT로 변환**합니다.
- 한 파일에 한국어(KRCC)와 영어(ENCC) 클래스가 함께 있는 경우가 많습니다 → **한국어 클래스 우선**.
- 버그였던 것: 같은 시작 시간에 ENCC 줄이 있으면 한국어 대사 끝 시간이 잘못 짧아졌습니다(4초 → 3초).
  해결: 원하는 클래스가 없는 SYNC 구간은 건너뛰고, 끝 시간은 **현재보다 늦은 다음 시작 시간**으로 정합니다.
- `&nbsp;` 만 있는 SYNC(빈 대사)는 출력하지 않고, 앞 대사의 끝 시간 역할만 합니다. 마지막 대사는 3초 표시.
  `<br>`은 줄바꿈, 나머지 태그 제거, HTML 엔티티 해제(`_clean_smi_text`).

### 2-3. 파일 이름 특수문자 (`[ ] ' , : 한글 띄어쓰기`)
- FFmpeg의 `subtitles=` 필터 안에서 경로를 이스케이프하는 것은 Windows에서 매우 불안정합니다(`:` 드라이브 문자, `'`, `[ ]`, `\`).
- 해결: **임시 작업 폴더**를 만들고 자막을 `sub.srt`/`sub.ass`, 폰트를 `fonts/subfont.otf` 처럼 **영어 이름으로 복사**한 뒤,
  FFmpeg를 `cwd=작업폴더`로 실행합니다. 필터에는 `subtitles=filename=sub.srt:fontsdir=fonts:force_style='FontName=…'` 처럼
  상대 경로만 들어가므로 이스케이프가 필요 없습니다.
- 입력·출력 영상 경로는 필터가 아니라 일반 인자(리스트로 `subprocess`에 전달)라 특수문자가 있어도 안전합니다.
- 폰트 family 이름에 `',:\[];="` 가 있으면 `font_family_for_ffmpeg`가 거부합니다(필터 문법 깨짐 방지).
- 같은 이름의 영상이 확장자만 다르면(`a.mp4`, `a.mkv`) 결과 이름을 `a_mp4`, `a_mkv`로 구분합니다.

### 2-4. 하드서브 커스텀 폰트 (설치하지 않은 폰트 사용)
- libass(FFmpeg 자막 엔진)는 **파일 이름이 아니라 폰트 내부의 family 이름**으로 폰트를 찾습니다.
  그래서 `core.read_font_names`가 OpenType `name` 테이블을 **순수 파이썬으로 직접 파싱**해 정확한 영어 family 이름
  (예: `Hakgyoansim Geurimilgi OTF R`)을 얻어 `force_style='FontName=…'`에 넣습니다.
- 폰트를 `fontsdir`에 넣고, 한글 글자가 없는 폰트를 대비해 `malgun.ttf`/`malgunbd.ttf`도 같이 복사(대체 글꼴)합니다.
- **검증 방법**: FFmpeg를 `-loglevel verbose`로 돌리면
  `fontselect: (Hakgyoansim Geurimilgi OTF R, 400, 0) -> HakgyoansimGeurimilgiOTF-R, …` 줄이 나옵니다.
  `->` 뒤가 Arial 등으로 바뀌었다면 폰트 대체 실패입니다. `Glyph 0x… not found` 는 글자 누락입니다.
  `core.check_sub_font`가 이걸 자동으로 검사하고, 앱은 폰트를 고를 때마다 실행해 결과를 화면에 보여 줍니다.
- 이 PC의 FFmpeg(gyan.dev full build)는 libass가 DirectWrite 폰트 공급자를 씁니다.

### 2-5. UI 폰트 로딩 (Tk에서 미설치 폰트 쓰기)
- Tk는 윈도우에 설치된 폰트만 씁니다. `gdi32.AddFontResourceExW(경로, FR_PRIVATE=0x10, 0)`로
  **이 프로그램 프로세스에만** 폰트를 임시 등록합니다(시스템에 설치하지 않음, 관리자 권한 불필요).
- Tk에서 보이는 이름은 영어 family가 아니라 **한글 이름 "학교안심 그림일기 OTF R"** 일 수 있습니다.
  `tk_family_for_file`이 폰트 파일의 한글 이름·영어 이름 후보 중 `tkfont.families()`에 실제로 있는 이름을 고릅니다.
- 폰트가 없으면 맑은 고딕으로 대체하고 "fonts 폴더에 넣어 주세요" 안내를 띄웁니다.
- 손글씨 폰트는 작아 보여서 기본 크기를 12(맑은 고딕일 땐 10)로, DPI 배율에 맞춰 여백·행 높이를 키웠습니다.
- 테스트 팁: 폰트 파일 바이트를 직접 고치면 체크섬이 깨져 GDI가 거부합니다(`AddFontResourceExW`가 0 반환).
  가짜 폰트가 필요하면 fontTools로 이름만 바꿔 새로 저장하세요(임시 폴더에만 설치).

### 2-6. 테마 구현 (`THEMES`, `apply_theme`, `set_titlebar`)
- 색은 `app.pyw`의 `THEMES["glow"|"flow"]` 딕셔너리 한 곳에서 관리합니다(bg, card, accent, btn, sel, err, ok, glow1/2 …).
- ttk "clam" 테마 위에 `style_all(P)`로 모든 위젯 스타일을 다시 칠합니다.
  콤보박스 드롭다운 목록은 ttk 스타일이 안 먹어서 `restyle_combo_popdown`으로 따로 칠합니다.
- 제목 표시줄: `DwmSetWindowAttribute` — 20(다크 모드, 구형 Win10은 19), 35(제목줄 배경색), 36(제목 글자색).
  Windows 10에서는 35/36이 무시될 수 있지만 오류 없이 넘어갑니다. 결과는 `self.titlebar_ok`에 저장.
- 부드러운 전환: 창의 `-alpha`를 내렸다가 색을 바꾸고 다시 올리는 페이드.
- 헤더 아래 그라데이션 띠는 Canvas(`draw_glow`)로 그립니다.

### 2-7. 시간 예측 (`core.TimeEstimator`)
- 처음엔 "남은 시간"을 평활(smoothing)했더니 실제보다 늦게 따라왔습니다(10초인데 12.3초 표시).
  → **처리 속도(rate)를 평활**하고 남은 시간 = 남은 양 / 속도로 계산하도록 바꿨습니다.
- 건너뛴 파일만큼 진행률이 갑자기 뛰면 속도가 과대평가되므로, 그 점프는 속도 계산에서 뺍니다(`mark_skip`).
- 시작 2초 미만 또는 진행률 1% 미만이면 "계산 중…". 0·음수·무한대 값은 `--:--` / `--`로 안전하게 표시.
- 실제 변환에서 예측 30.2초 vs 실제 30.7초로 확인했습니다.

### 2-8. 화면 배치와 종료 처리
- 창이 작을 때 맨 아래 작업 기록이 잘리던 문제 → **아래쪽 요소부터 pack**하고 목록(트리)이 남은 공간을 채우게 했습니다.
- 창을 닫은 뒤 `invalid command name …poll_queue` 오류 → `on_destroy`에서 예약된 `after` 작업을 모두 취소합니다.
- 진행률이 뒤로 가지 않도록 `run_batch`에서 단조 증가를 보장합니다.
- 작은 파일 용량이 "0.0MB"로 보이던 것 → `_mb`가 KB/MB/GB를 골라 표시합니다.

### 2-9. 배포판(.exe)
- PyInstaller로 묶으면 `__file__`이 내부 폴더(`_internal`)를 가리킵니다.
  그래서 `core.APP_DIR`은 `sys.frozen`일 때 **exe가 있는 폴더**를 씁니다(옆의 `fonts/`, `ffmpeg/`를 찾기 위해).
  아이콘처럼 exe 안에 묶인 파일은 `app.RES_DIR`(= `sys._MEIPASS`)에서 찾습니다.
- 설정·오류 기록은 프로그램 폴더가 아니라 `%APPDATA%\영상자막합병기`에 씁니다(Program Files 등 쓰기 금지 폴더 대응).
- `build.ps1` 관련 함정 (Windows PowerShell 5.1):
  - BOM 없는 UTF-8 스크립트는 한글이 깨져 문법 오류 → **UTF-8 BOM으로 저장**.
  - PyInstaller는 정보 메시지를 stderr로 출력 → `$ErrorActionPreference="Stop"`이면 멈춤 → `Invoke-Native` 함수로 감싸 종료 코드로만 판단.
  - `python -c "여러 줄"`은 따옴표가 깨짐 → zip 생성 코드는 임시 `.py` 파일로 실행.
  - 한글 파일 이름이 깨지지 않도록 zip은 PowerShell `Compress-Archive` 대신 파이썬 `zipfile`로 만듭니다.
- `--selftest` 모드: GUI를 띄워 폰트·테마·FFmpeg 폰트 확인·실제 하드서브 변환까지 수행 후 JSON 보고서를 쓰고 종료합니다.

### 2-10. 테스트할 때 주의
- 화면 캡처는 `CopyFromScreen`을 쓰면 사용자의 다른 창이 찍힙니다 → **`PrintWindow`(flag 2)로 해당 창만** 캡처.
  Tk 프로그램을 같은 스레드에서 캡처하면 멈추므로 별도 프로세스로 캡처하면서 `root.update()`를 돌립니다.
- 사용자가 프로그램을 켜 둔 상태일 수 있습니다. **내가 띄운 프로세스만** 종료하세요.
- 더미 영상 만들기 예: `ffmpeg -f lavfi -i testsrc=size=640x360:rate=25:duration=5 -f lavfi -i sine=duration=5 -c:v libx264 -c:a aac -shortest 테스트.mp4`
- 테스트 폴더 이름에 일부러 한글·`[ ]`·`'`·띄어쓰기를 넣어 경로 처리까지 확인하세요.

---

## 3. 앞으로 수정할 때 주의할 점
1. **원본 보호가 최우선**: 출력은 `압축완료` 안에만, 작업 중 파일은 `.작업중` 이름으로 쓰고 성공 후 교체. 이 흐름을 깨지 마세요.
2. `scan`은 `압축완료` 폴더를 반드시 제외해야 합니다(결과물 재압축 무한 반복 방지).
3. 자막 필터에 **절대 경로를 넣지 마세요.** 작업 폴더 + 영어 이름 복사 방식을 유지하세요.
4. 하드서브 폰트를 바꾸는 코드를 건드렸다면 FFmpeg verbose 로그의 `fontselect` 줄로 Arial 대체가 없는지 꼭 확인하세요.
5. `core.py`는 화면과 독립적으로 유지하세요(엔진만 따로 테스트 가능해야 함). 화면 갱신은 큐(`queue`)로만 전달합니다(작업 스레드에서 Tk 직접 호출 금지).
6. 새 설정 항목은 `settings.json`에 추가하되, 예전 설정 파일에 그 키가 없어도 동작하게 기본값을 두세요.
7. 코드에 개인 경로(`C:\Users\…`)나 이메일을 넣지 마세요. 업로드 전 `git grep -i "Users\\\\"` 등으로 확인.
8. 새 외부 구성요소(폰트·라이브러리)를 배포판에 넣으면 `THIRD_PARTY_NOTICES.md`에 라이선스와 출처를 추가하세요.
9. 버전을 올릴 땐 `APP_VERSION` → 빌드 → 분리 폴더 `--selftest` 검증 → 커밋/푸시 → `gh release create` 순서(CLAUDE.md 참고).

## 4. 아직 하지 않은 것 / 아이디어
- 코드 서명 인증서가 없어서 처음 실행 시 "Windows의 PC 보호" 경고가 뜹니다(README에 안내함).
- 배포 zip이 약 186MB인데, 대부분 FFmpeg(약 460MB, 압축 전)입니다. 줄이려면 필요한 기능만 넣은 더 작은 FFmpeg 빌드를 쓰는 방법이 있습니다.
- 자동 업데이트 확인 기능은 없습니다.
