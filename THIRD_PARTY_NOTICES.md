# 외부 구성요소 라이선스 및 출처 (Third-Party Notices)

이 프로그램의 소스코드는 MIT 라이선스(`LICENSE`)입니다.
배포판(.zip)에는 아래 외부 구성요소가 함께 들어 있으며, 각 구성요소는 **각자의 라이선스**를 따릅니다.

| 구성요소 | 용도 | 라이선스 | 출처 |
|---|---|---|---|
| 학교안심 그림일기 OTF R (Hakgyoansim Geurimilgi) | 화면·자막 기본 글꼴 | SIL Open Font License 1.1 | © KERIS(한국교육학술정보원) · 디자인: 헤움디자인 · 배포: 교육부·17개 시도교육청·KERIS |
| FFmpeg 9.1 (gyan.dev 정적 빌드) | 영상 변환·자막 입히기 | GNU GPL v3 | https://ffmpeg.org · 빌드: https://www.gyan.dev/ffmpeg/builds/ |
| Python | 프로그램 실행 환경 (배포판에 포함) | PSF License | https://www.python.org |
| Tcl/Tk | 화면(GUI) | Tcl/Tk License (BSD 계열) | https://www.tcl.tk |
| tkinterdnd2 / tkDnD | 폴더 끌어다 놓기 | MIT / BSD 계열 | https://github.com/Eliav2/tkinterdnd2 |
| PyInstaller (부트로더) | .exe 실행 파일 제작 | GPL v2 + 배포 예외 조항 | https://pyinstaller.org |

## 폰트 (SIL Open Font License 1.1)
- 파일: `fonts/Hakgyoansim Geurimilgi OTF R.otf`
- 라이선스 전문: `fonts/OFL.txt`
- OFL 폰트는 자유롭게 사용·복제·재배포할 수 있지만, **폰트 파일 자체를 단독으로 판매할 수는 없습니다.**
- 다른 폰트를 `fonts` 폴더에 넣어 쓰는 경우, 그 폰트의 라이선스는 사용자가 직접 확인해 주세요.

## FFmpeg (GNU GPL v3)
- 배포판의 `ffmpeg/bin/ffmpeg.exe`, `ffmpeg/bin/ffprobe.exe` 는 gyan.dev 에서 배포하는 FFmpeg 9.1 "full_build" 정적 빌드를 **수정 없이** 그대로 포함한 것입니다.
- FFmpeg 라이선스 전문과 빌드 정보: 배포판의 `ffmpeg/LICENSE`, `ffmpeg/README.txt`
- FFmpeg 소스코드: https://github.com/FFmpeg/FFmpeg/commit/74e4393595 (빌드에 쓰인 버전)
  · 전체 소스: https://ffmpeg.org/download.html
  · 빌드 구성 정보: https://www.gyan.dev/ffmpeg/builds/
- 이 프로그램은 FFmpeg를 별도의 실행 파일로 호출해서 사용하며, FFmpeg 코드를 이 프로그램 안에 합치지 않았습니다.
