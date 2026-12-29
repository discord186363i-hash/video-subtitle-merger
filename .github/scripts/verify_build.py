# -*- coding: utf-8 -*-
"""자동으로 만든 배포 zip을 점검합니다. (깃허브의 윈도우 컴퓨터에서 실행)
1) 분리된 임시 폴더에 zip을 풀고, 파이썬·FFmpeg가 안 보이는 상태로 exe를 --selftest 실행
2) 결과 영상의 코덱·길이·자막을 ffprobe로 확인하고, 하드서브가 화면에 새겨졌는지 픽셀로 확인
3) 소프트서브·내장 자막·취소를 윈도우에서 엔진(core.py)으로 확인"""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = "영상자막합병기"
failed = []


def check(name, ok, info=""):
    print(("통과  " if ok else "실패  ") + name + ("" if ok else f"  → {info}"), flush=True)
    if not ok:
        failed.append(name)


def main():
    version = re.search(r'APP_VERSION = "(.+)"', open(os.path.join(ROOT, "app.pyw"), encoding="utf-8").read()).group(1)
    zips = glob.glob(os.path.join(ROOT, "release", "*.zip"))
    check("zip 1개, 이름에 버전", [os.path.basename(z) for z in zips] == [f"VideoSubtitleMerger-v{version}-windows-x64.zip"], zips)
    tmp = tempfile.mkdtemp(prefix="점검 ")
    with zipfile.ZipFile(zips[0]) as z:
        check("zip 손상 없음", z.testzip() is None)
        z.extractall(tmp)
    app_dir = os.path.join(tmp, APP)
    for f in (f"{APP}.exe", "사용방법.txt", "ffmpeg/LICENSE", "ffmpeg/README.txt", "fonts/OFL.txt",
              "licenses/THIRD_PARTY_NOTICES.md"):
        check(f"들어 있음: {f}", os.path.isfile(os.path.join(app_dir, f)))
    bin_dir = os.path.join(app_dir, "ffmpeg", "bin")
    ffmpeg, ffprobe = os.path.join(bin_dir, "ffmpeg.exe"), os.path.join(bin_dir, "ffprobe.exe")

    def ff(*args):
        return subprocess.run([ffmpeg, "-v", "error", "-y", *args], check=True, capture_output=True).stdout

    def probe(path):
        r = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-show_chapters",
                            "-of", "json", path], capture_output=True, check=True)
        d = json.loads(r.stdout.decode("utf-8"))
        kind = lambda t: [s for s in d["streams"] if s["codec_type"] == t]
        return {"v": kind("video")[0]["codec_name"], "a": len(kind("audio")), "s": len(kind("subtitle")),
                "chapters": len(d["chapters"]), "dur": float(d["format"]["duration"])}

    def bright(path, sec):
        """그 시각 화면에서 아주 밝은 점의 수 (파란 배경이라 흰 자막이 있을 때만 많아진다)"""
        return sum(b > 200 for b in ff("-ss", str(sec), "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"))

    # 시험용 영상 (파란 화면 4초)
    vids = os.path.join(tmp, "시험 [영상] it's 폴더")
    os.makedirs(vids)
    srt = "1\n00:00:01,000 --> 00:00:03,000\n{}\n"
    inner, chap = os.path.join(tmp, "in.srt"), os.path.join(tmp, "chap.txt")
    open(inner, "w", encoding="utf-8").write(srt.format("안에 든 자막"))
    open(chap, "w", encoding="utf-8").write(";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={a}\nEND={a + 2000}\ntitle=장면\n" for a in (0, 2000)))
    src = ["-f", "lavfi", "-i", "color=blue:size=640x360:rate=25:duration=4,noise=alls=12:allf=t",
           "-f", "lavfi", "-i", "sine=duration=4"]
    enc = ["-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "8", "-c:a", "aac"]
    v_pair, v_inner, v_plain = (os.path.join(vids, n) for n in ("가 짝자막 [1화]'s.mp4", "나 내장자막.mkv", "다 자막없음.mp4"))
    ff(*src, *enc, v_pair)
    open(v_pair[:-4] + ".srt", "w", encoding="cp949").write(srt.format("한글 자막 시험 ABC"))
    ff(*src, "-i", inner, "-i", chap, "-map", "0", "-map", "1", "-map", "2", "-map_metadata", "3", *enc, "-c:s", "srt", v_inner)
    ff(*src, *enc, v_plain)
    digest = lambda: {f: hashlib.sha256(open(os.path.join(vids, f), "rb").read()).hexdigest()
                      for f in os.listdir(vids) if os.path.isfile(os.path.join(vids, f))}
    before = digest()

    # 1) 진짜 exe를 깨끗한 환경에서 실행
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    sysroot = os.environ.get("SystemRoot", r"C:\Windows")
    env["PATH"] = os.path.join(sysroot, "System32") + os.pathsep + sysroot
    env["APPDATA"] = os.path.join(tmp, "appdata")
    env["LOCALAPPDATA"] = os.path.join(tmp, "localappdata")
    report = os.path.join(tmp, "report.json")
    try:
        subprocess.run([os.path.join(app_dir, f"{APP}.exe"), "--selftest", report, vids], env=env, timeout=300)
    except subprocess.TimeoutExpired:
        check("exe가 제시간에 끝남", False, "5분 초과")
    if not os.path.isfile(report):
        check("exe 점검 보고서", False, "보고서가 만들어지지 않음")
        return
    r = json.load(open(report, encoding="utf-8"))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    inside = lambda p: bool(p) and os.path.realpath(p).startswith(os.path.realpath(app_dir))
    check("exe 실행 성공", r["ok"], r.get("error"))
    if not r["ok"]:
        return
    check("exe로 실행됨", r["frozen"])
    check("창 제목 버전", r["title"].endswith("v" + version), r["title"])
    check("끌어다 놓기 기능", r["has_dnd"])
    check("프로그램 폴더 안의 FFmpeg·폰트 사용", all(inside(r[k]) for k in ("ffmpeg", "ffprobe", "fonts_dir", "sub_font_path")))
    check("화면 폰트", "학교안심" in r["ui_family"] or "Hakgyoansim" in r["ui_family"], r["ui_family"])
    check("자막 폰트", str(r["font_check"].get("used")).startswith("HakgyoansimGeurimilgiOTF"), r["font_check"])
    check("아이콘", r["icon_exists"])
    if not all(all(t["titlebar_ok"]) and t["titlebar_ok"] for t in r["themes"].values()):
        print("참고  제목 표시줄 색은 이 윈도우에서 확인되지 않음 (윈도우 11에서 확인 필요)")
    for key in ("results", "results_h265"):
        check(f"{key} 전부 성공", len(r[key]) == 3 and all(x["status"] == "ok" for x in r[key]), r[key])
    out = os.path.join(vids, "압축완료")
    for name, subs, chapters in (("가 짝자막 [1화]'s.mp4", 0, 0), ("나 내장자막.mkv", 1, 2), ("다 자막없음.mp4", 0, 0)):
        p = os.path.join(out, name)
        i = probe(p) if os.path.isfile(p) else None
        check(f"결과: {name}", bool(i) and i["v"] == "hevc" and i["a"] == 1 and i["s"] == subs
              and i["chapters"] == chapters and abs(i["dur"] - 4) < 0.2, i)
    hard = os.path.join(out, os.path.basename(v_pair))
    if os.path.isfile(hard):
        n0, n1 = bright(hard, 0.4), bright(hard, 2)
        check(f"자막이 화면에 새겨짐 (밝은 점 {n0} → {n1})", n0 < 10 and n1 > 60, "흰 자막이 보이지 않음")

    # 2) 엔진을 윈도우에서 직접 확인
    os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]
    sys.dont_write_bytecode = True
    sys.path.insert(0, ROOT)
    import core
    jobs = core.scan(vids)
    check("압축완료 폴더는 다시 찾지 않음", len(jobs) == 3, len(jobs))
    tools = (ffmpeg, ffprobe)
    s, m, _ = core.process_job(jobs[0], "balanced", "hard", tools=tools)
    check("재실행 시 건너뛰기", s == "skipped", m)
    for codec, want in (("h264", "h264"), ("h265", "hevc")):
        s, m, p = core.process_job(jobs[0], "small", "soft", skip_existing=False, tools=tools, codec=codec)
        i = probe(p)
        check(f"소프트서브 {codec}", s == "ok" and p.endswith(".mkv") and i["v"] == want and i["s"] == 1, (m, i))
    ev = threading.Event()
    ev.set()
    try:
        core.process_job(jobs[2], "high", "hard", ev, skip_existing=False, tools=tools, codec="h265")
        check("취소", False)
    except core.Cancelled:
        check("취소", not [f for f in os.listdir(out) if ".작업중" in f], os.listdir(out))
    check("원본 그대로", digest() == before)


if __name__ == "__main__":
    main()
    print(f"\n점검 결과: 실패 {len(failed)}개", failed or "")
    sys.exit(1 if failed else 0)
