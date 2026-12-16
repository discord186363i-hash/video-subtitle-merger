# 영상 자막 합병기 - 배포용 패키지(.zip) 만들기
#   사용법(PowerShell):  .\build.ps1                    # FFmpeg 자동 탐색
#                        .\build.ps1 -FFmpegDir "C:\ffmpeg"   # ffmpeg.exe/ffprobe.exe/LICENSE 가 있는 폴더 지정
#   결과물: release\VideoSubtitleMerger-v<버전>-windows-x64.zip
param(
    [string]$FFmpegDir = "",
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
function Invoke-Native { param([scriptblock]$Cmd) $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"; & $Cmd 2>&1 | ForEach-Object { Write-Host "$_" }; $code = $LASTEXITCODE; $ErrorActionPreference = $old; return $code }
$Root = $PSScriptRoot
Set-Location $Root

$Version = (Select-String -Path "$Root\app.pyw" -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$AppName = "영상자막합병기"
Write-Host "== 버전 $Version 빌드 시작 =="

# 1) FFmpeg 찾기 (ffmpeg.exe 와 ffprobe.exe 가 같은 bin 폴더에 있어야 함)
if (-not $FFmpegDir) {
    $exe = (Get-Command ffmpeg -ErrorAction SilentlyContinue).Source
    $cands = @()
    $cands += Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\*FFmpeg*\*\bin\ffmpeg.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    if ($exe) { $cands += $exe }
    foreach ($c in $cands) {
        $bin = Split-Path $c
        if ((Test-Path "$bin\ffprobe.exe") -and ((Get-Item $c).Length -gt 1MB)) { $FFmpegDir = Split-Path $bin; break }
    }
}
$FFbin = if (Test-Path "$FFmpegDir\bin\ffmpeg.exe") { "$FFmpegDir\bin" } else { $FFmpegDir }
if (-not (Test-Path "$FFbin\ffmpeg.exe") -or -not (Test-Path "$FFbin\ffprobe.exe")) {
    throw "FFmpeg(ffmpeg.exe, ffprobe.exe)를 찾지 못했습니다. -FFmpegDir 로 위치를 지정해 주세요."
}
Write-Host "FFmpeg: $FFbin"

# 2) PyInstaller 로 실행 파일(.exe) 만들기
$code = Invoke-Native { & $Python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller }
if ($code[-1]) { throw "pip 설치 실패" }
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
$code = Invoke-Native { & $Python -m PyInstaller --noconfirm --clean --windowed --onedir `
    --name $AppName --icon icon.ico `
    --add-data "icon.ico;." `
    --collect-all tkinterdnd2 `
    app.pyw }
if ($code[-1]) { throw "PyInstaller 실패" }

# 3) 폰트, FFmpeg, 설명서, 라이선스를 실행 파일 옆에 복사
$Out = "$Root\dist\$AppName"
New-Item -ItemType Directory -Force "$Out\fonts", "$Out\ffmpeg\bin", "$Out\licenses" | Out-Null
Copy-Item "$Root\fonts\*" "$Out\fonts\"
Copy-Item "$FFbin\ffmpeg.exe", "$FFbin\ffprobe.exe" "$Out\ffmpeg\bin\"
$FFroot = Split-Path $FFbin
foreach ($f in "LICENSE", "README.txt") { if (Test-Path "$FFroot\$f") { Copy-Item "$FFroot\$f" "$Out\ffmpeg\" } }
Copy-Item "$Root\LICENSE" "$Out\licenses\LICENSE-영상자막합병기.txt"
Copy-Item "$Root\THIRD_PARTY_NOTICES.md" "$Out\licenses\THIRD_PARTY_NOTICES.md"
Copy-Item "$Root\사용방법.txt" "$Out\사용방법.txt"

# 4) zip 으로 묶기 (한글 파일 이름이 깨지지 않도록 파이썬 zipfile 사용)
New-Item -ItemType Directory -Force "$Root\release" | Out-Null
$Zip = "$Root\release\VideoSubtitleMerger-v$Version-windows-x64.zip"
Remove-Item $Zip -ErrorAction SilentlyContinue
$py = @'
import os, sys, zipfile
src, dst = sys.argv[1], sys.argv[2]
base = os.path.dirname(src)
with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for r, _, fs in os.walk(src):
        for f in fs:
            p = os.path.join(r, f)
            z.write(p, os.path.relpath(p, base))
'@
# (Windows PowerShell 5.1은 따옴표를 깨뜨리므로 임시 .py 파일로 실행)
$zipPy = "$Root\build\make_zip.py"
[IO.File]::WriteAllText($zipPy, $py, (New-Object Text.UTF8Encoding $false))
$code = Invoke-Native { & $Python $zipPy $Out $Zip }
if ($code[-1]) { throw "zip 만들기 실패" }
$mb = [math]::Round((Get-Item $Zip).Length / 1MB, 1)
Write-Host "== 완료: $Zip ($mb MB) =="
