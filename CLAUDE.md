# 영상 자막 합병기 — Claude 작업 안내서

> 새 세션을 시작하면 이 파일을 먼저 읽고, 자세한 이력·주의점은 [HANDOFF.md](HANDOFF.md)를 보세요.

## ⚠️ 사용자 규칙 (가장 중요)
1. **사용자는 개발 지식이 전혀 없는 비전문가입니다.** 항상 **쉬운 한국어**로, 전문용어는 풀어서 설명하세요.
   단계마다 "무엇을 왜 하는지"를 짧게 알려 주세요.
2. **기능을 수정할 때마다 반드시 직접 검증한 뒤에 보고하세요.**
   - 더미 영상·자막을 FFmpeg로 만들어 실제로 변환해 보고, `ffprobe`로 결과(코덱·길이·해상도·자막 트랙)를 교차 확인
   - 하드서브는 결과 영상의 프레임을 뽑아 자막이 실제로 새겨졌는지 눈으로 확인
   - 기존 기능이 깨지지 않았는지 회귀 테스트 (원본 미변경, `압축완료` 저장, 재실행 시 건너뛰기 등)
   - 테스트용 파일·임시 폴더는 끝나면 반드시 삭제
   - 실패하면 고칠 때까지 반복하고, 통과하지 못한 항목은 숨기지 말고 그대로 알릴 것
3. 원본 영상·자막은 **절대 수정·삭제 금지**. 결과는 항상 `압축완료` 하위 폴더에만 씁니다.
4. 깃허브 업로드(push)·릴리즈 배포처럼 외부에 공개되는 작업은 **사용자에게 먼저 확인**받으세요.
5. 사용자의 개인 이메일·PC 경로를 코드나 커밋에 넣지 마세요.
   커밋 작성자는 `discord186363i-hash <286557521+discord186363i-hash@users.noreply.github.com>` 를 씁니다.

## 프로그램 목적
폴더를 고르면 그 안(하위 폴더 포함)의 영상을 찾아
- **이름이 같은 자막이 있으면** → 자막 합병(하드서브/소프트서브) + 압축
- **자막이 없으면** → 압축만

을 일괄 처리하는 Windows용 데스크톱 프로그램입니다. 파이썬·FFmpeg를 몰라도 zip을 풀어 exe만 실행하면 쓸 수 있게 배포합니다.

- 저장소: https://github.com/discord186363i-hash/video-subtitle-merger (Public)
- 현재 버전: **v1.0.3** (`app.pyw`의 `APP_VERSION`)

## 파일 구조
| 파일 | 역할 |
|---|---|
| `app.pyw` | 화면(GUI, tkinter + ttk "clam" + tkinterdnd2). 테마, 폰트 로딩, 설정 저장, 진행/시간 표시, `--selftest` 점검 모드 |
| `core.py` | 변환 엔진(화면과 분리, 단독 테스트 가능). 스캔, 자막 인코딩/SMI 변환, 폰트 이름 해석, FFmpeg 명령 생성·실행, 시간 예측 |
| `fonts/` | 기본 폰트 `Hakgyoansim Geurimilgi OTF R.otf` + `OFL.txt` (사용자가 .otf/.ttf를 넣으면 자막 폰트 목록에 나타남) |
| `icon.ico` | 프로그램 아이콘 |
| `build.ps1` | 배포용 zip 빌드 스크립트 (PyInstaller) |
| `.github/` | 자동 빌드 설정, 점검·화면 사진 스크립트 |
| `tests/test_core.py` | 엔진 자동 시험 (`python tests/test_core.py`, 1분 안팎). 기능을 고치면 시험도 추가 |
| `사용방법.txt` | 배포판에 들어가는 사용자 설명서 |
| `README.md` | 깃허브 첫 화면 (한국어, 다운로드 방법 그림 설명) |
| `docs/*.png` | README용 화면 사진 (후광/흐름) |
| `LICENSE`, `THIRD_PARTY_NOTICES.md` | MIT(코드), OFL(폰트), GPLv3(FFmpeg) 등 출처 |
| `requirements.txt` | `tkinterdnd2` (빌드 시 `pyinstaller`) |

깃에 올리지 않는 것(`.gitignore`): `build/ dist/ release/ *.spec ffmpeg/ __pycache__/ *.lnk 압축완료/`, 테스트 영상·자막 등.

## 핵심 기능과 의도
- **스캔**: `core.scan(folder)` — mp4/mkv/avi/mov/wmv/flv/webm 등. `압축완료` 폴더 안은 다시 찾지 않음(무한 재압축 방지).
  자막 우선순위 `.srt > .ass > .ssa > .smi > .sami`, `영상.ko.srt` 같은 언어 태그도 매칭.
- **여러 폴더** (`App.add_folders`, `core.add_folder`): 폴더를 계속 추가해 한 번에 처리. 같거나 겹치는 폴더는 합쳐서 영상이 두 번 처리되지 않게 함. 작업을 다 마친 뒤 추가하면 새 목록으로 시작(`batch_done`).
- **자세한 결과** (`core.media_summary`/`detail_lines`, `App.show_report`): 영상별 용량·형식·시간을 창과 `작업기록.txt`에 남김. **옵션 설명** 창 내용은 `app.OPTION_HELP`(수치를 바꾸면 함께 수정).
- **출력**: 원본 폴더 아래 `압축완료/`. 작업 중에는 `이름.작업중.mp4`로 쓰고 성공하면 바꿔 이름 붙임(실패 시 찌꺼기 삭제).
  압축 결과가 원본보다 크면(자막 없는 경우) 원본을 그대로 복사. 실패 이유는 `압축완료/작업기록.txt`에 쉬운 한국어로.
- **압축 프리셋** (`core.PRESETS`): 고화질(CRF20/slow/192k) · **추천 균형(CRF23, 기본)** · 최대 줄이기(CRF28/96k/720p 축소). libx264 + aac.
- **영상 형식** (`core.CODECS`): H.264(기본) / H.265(화면의 "H.265로 용량 더 줄이기" 체크박스). H.265는 프리셋마다 별도 CRF(21/24/28)를 쓰고, mp4에는 `hvc1` 태그를 붙임(애플 기기 재생용).
  `copy`는 압축 안 함(자막만 넣기, 항상 소프트서브). 5.1/7.1채널 소리는 `SURROUND_ABR`로 용량을 더 줌.
- **빠른 변환** (`core.FAST`): veryfast 프리셋 + 화질이 비슷해지는 별도 CRF. 기본은 꺼짐.
- **그래픽카드 변환** (`core.gpu_args`, `check_gpu`, `GPU_CQ`): NVIDIA NVENC. 켤 때 실제로 짧게 압축해 보고 가능할 때만 체크 가능. 실패한 영상은 일반 방식으로 자동 재시도. `fast`보다 우선.
- **미리 검사** (`core.compress_ratio`): 자막 없는 180초 이상 영상은 최대 4곳×5초를 실제 설정으로 압축해 보고, 원본의 1.15배 이상이면 바로 원본 복사.
- **용량 상한**: 자막이 있는 영상은 원본 영상 비트레이트를 `-maxrate`로 걸어 크게 불어나지 않게 함.
- **HDR** (`core.hdr_filter`): PQ/HLG 영상은 자막을 새기기 전에 일반 색(bt709)으로 변환. **절전 방지** (`core.keep_awake`).
- **작은 화면 배치** (`App.set_compact`): 창 높이가 `full_height`보다 낮으면 일부를 접고, 목록과 작업 기록이 같은 자리를 번갈아 씀.
- **새 버전 알림** (`find_new_version`): 켤 때 GitHub API에서 최신 태그만 확인. 실패하면 조용히 넘어감.
- **자막 방식**: 하드서브(기본, mp4) / 소프트서브(mkv에 한국어 자막 트랙).
- **영상에 내장된 자막** (`core.plan_embedded`): 짝 자막이 없거나 소프트서브면 유지(보통 mkv, 내장 자막이 모두 mov_text면 mp4), 하드서브면 넣지 않고 작업 기록에 안내. 챕터는 항상 유지.
- **자막 인코딩**: UTF-8 / UTF-8 BOM / UTF-16 / CP949 자동 판별, SMI→SRT 자동 변환.
- **UI 폰트**: 학교안심 그림일기 OTF R. 설치하지 않아도 `fonts/`에서 이 프로그램 전용으로 로딩(`AddFontResourceExW`, FR_PRIVATE). 없으면 맑은 고딕.
- **테마**: `후광`(어두운, 파랑/보라) / `흐름`(밝은, 하늘/청록/라벤더). 윈도우 11 제목 표시줄 색까지 변경, 전환 시 페이드. 마지막 선택 저장.
- **하드서브 커스텀 폰트**: `fonts/` 목록 또는 [폰트 파일 선택]. 미설치 폰트도 FFmpeg `fontsdir`로 사용.
  선택 즉시 `check_sub_font`가 FFmpeg로 1프레임 시험해서 실제 사용된 폰트를 확인(Arial 대체 여부 검사).
- **시간 표시**: 경과 / `약 MM:SS 남음` / `오후 2:15 완료 예정` / 현재 파일 진행률 / 남은 파일 수. 초반엔 "계산 중…".
- **설정 저장**: `%APPDATA%\영상자막합병기\settings.json` (theme, sub_font, preset, codec, fast, gpu, sub_mode, skip_existing). 오류 기록도 같은 폴더 `오류기록.txt`.

## 개발 환경 (포맷 후 다시 준비하기)
```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
winget install Git.Git
winget install GitHub.cli
git clone https://github.com/discord186363i-hash/video-subtitle-merger.git
cd video-subtitle-merger
python -m pip install -r requirements.txt pyinstaller
python app.pyw          # 소스로 실행
```
- 깃허브 로그인은 사용자가 직접: `gh auth login` (웹 브라우저로 로그인 선택). 비밀번호·토큰을 대신 입력하지 말 것.
- FFmpeg 찾는 순서(`core.find_tool`): 프로그램 폴더 `ffmpeg\bin` → PATH → WinGet 설치 폴더 → `C:\ffmpeg\bin`.

## 빌드 & 배포
```powershell
.\build.ps1        # 결과: release\VideoSubtitleMerger-v<버전>-windows-x64.zip (약 186MB)
```
- PyInstaller one-folder(`--windowed`), `--collect-all tkinterdnd2`. 빌드 후 `fonts/`, `ffmpeg/bin/ffmpeg.exe·ffprobe.exe`, FFmpeg LICENSE, `licenses/`, `사용방법.txt`를 exe 옆에 복사해서 zip.
- PS 5.1에서 한글이 깨지지 않도록 `build.ps1`은 **UTF-8 BOM**으로 저장해야 함.

**자동 빌드 (GitHub Actions)** — `.github/workflows/build-windows.yml`
- 프로그램 파일을 `main`이나 `claude/**` 브랜치에 push하면 깃허브의 윈도우 컴퓨터가 zip을 만들고 `.github/scripts/verify_build.py`로 점검합니다.
- 결과 zip은 실행 기록 페이지의 Artifacts에 30일간 보관됩니다. **다운로드 페이지(Releases)에는 자동으로 공개하지 않습니다.**
- FFmpeg는 v1.0.0 릴리즈 zip에서 꺼내 씁니다(SHA-256 확인). 그 릴리즈를 지우면 빌드가 안 됩니다. FFmpeg를 바꾸면 `THIRD_PARTY_NOTICES.md`도 함께 고치세요.

**배포판 검증 (배포 전에 필수)** — 소스 폴더와 분리된 임시 폴더에 zip을 풀고, PATH에서 파이썬·FFmpeg를 빼고 실행:
```powershell
$env:PATH="C:\Windows\System32;C:\Windows"; $env:APPDATA="<임시폴더>\appdata"
& "<임시폴더>\영상자막합병기\영상자막합병기.exe" --selftest "<임시폴더>\report.json" "<더미영상폴더>"
```
`report.json`에서 확인: `frozen:true`, ffmpeg/fonts 경로가 임시 폴더 안, `ui_family`가 학교안심, 두 테마 `titlebar_ok`, `font_check.used`가 `HakgyoansimGeurimilgiOTF-R`, `results`(H.264)와 `results_h265`(H.265)가 전부 `ok`. 끝나면 임시 폴더 삭제.

**새 버전 배포 순서**
1. `app.pyw`의 `APP_VERSION` 올리기 → 테스트 → README의 zip 파일 이름(버전)과 `docs/release-notes/v1.x.x.md`(변경 내용, 쉬운 한국어) 작성
2. 커밋 & 작업용 브랜치에 `git push` (사용자 확인 후) → 자동 빌드·점검 통과 확인
3. 사용자가 실행 기록 페이지에서 zip을 받아 직접 확인
4. `publish-release.yml`의 두 `default` 값(버전, 확인한 빌드의 실행 기록 번호)을 바꾸고, 사용자 승인 후 `main`에 합치기
5. **사용자가 직접** 깃허브 Actions → "새 버전 공개" → [Run workflow]를 누르면 확인한 zip이 그대로 공개됨
   (클라우드 세션에서는 태그·릴리즈 만들기가 막혀 있음. 우회하지 말 것)
6. 다운로드 링크는 `releases/latest`라 그대로 유지됨. (자동 빌드를 못 쓸 때만 `.\build.ps1` + 위 배포판 검증 + `gh release create`)
