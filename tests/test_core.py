# -*- coding: utf-8 -*-
"""변환 엔진(core.py) 자동 시험.   실행: python tests/test_core.py   (FFmpeg 필요, 1분 안팎)
더미 영상·자막을 임시 폴더에 만들어 실제로 변환하고 ffprobe로 확인한 뒤, 임시 폴더를 지웁니다."""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core

FFMPEG, FFPROBE = core.find_tool("ffmpeg"), core.find_tool("ffprobe")
FONT = core.find_default_font_file()
results = []


def check(name, ok, info=""):
    results.append((name, bool(ok)))
    print(("통과  " if ok else "실패  ") + name + ("" if ok else f"  → {info}"), flush=True)


def ff(*args):
    r = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", *map(str, args)], capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-800:])
    return r.stdout


def info_of(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-show_chapters", "-of", "json", path],
                       capture_output=True, check=True)
    d = json.loads(r.stdout.decode("utf-8"))
    kind = lambda t: [s for s in d["streams"] if s["codec_type"] == t]
    return {"v": kind("video")[0], "a": kind("audio"), "s": kind("subtitle"), "t": kind("attachment"),
            "c": len(d["chapters"]), "dur": float(d["format"]["duration"]), "size": int(d["format"]["size"])}


def sub_text(path, n=0):
    return ff("-i", path, "-map", f"0:s:{n}", "-f", "srt", "-").decode("utf-8")


def plays_clean(path):
    return not subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-i", path, "-f", "null", "-"], capture_output=True).stderr


def gray(path, sec):
    """그 시각 화면의 밝기 값들"""
    return ff("-ss", sec, "-i", path, "-frames:v", 1, "-f", "rawvideo", "-pix_fmt", "gray", "-")


def srt(text, a=1, b=3):
    return f"1\n00:00:0{a},000 --> 00:00:0{b},000\n{text}\n"


def write(path, text, enc="utf-8"):
    with open(path, "w", encoding=enc) as f:
        f.write(text)
    return path


def make(path, src="testsrc2=size=640x360:rate=25", dur=4, inner=(), args=(), chapters=False, crf=8):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    a = ["-f", "lavfi", "-i", f"{src}:duration={dur}", "-f", "lavfi", "-i", f"sine=duration={dur}"]
    for s in inner:
        a += ["-i", s]
    if chapters:
        a += ["-i", chapters]
    a += ["-map", 0, "-map", 1]
    for i in range(len(inner)):
        a += ["-map", i + 2]
    if chapters:
        a += ["-map_metadata", len(inner) + 2]
    ff(*a, "-c:v", "libx264", "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "aac", *args, path)
    return path


def job_for(path):
    d, name = os.path.split(path)
    return [j for j in core.scan(d) if os.path.basename(j.video) == name][0]


def run(path, preset="balanced", mode="hard", **kw):
    ev = kw.pop("cancel", None) or threading.Event()
    return core.process_job(job_for(path), preset, mode, ev, skip_existing=False, sub_font=FONT, **kw)


def leftovers(root):
    return [f for f in glob.glob(os.path.join(glob.escape(root), "**", "*"), recursive=True) if core.TEMP_MARK in f]


# ------------------------------------------------------------------ 시험들 (각각 자기 폴더를 쓴다)
def test_batch(d):
    """스캔·일괄 처리·원본 보호·건너뛰기·손상 파일 (이름에 까다로운 글자 포함)"""
    r = os.path.join(d, "시험 [영상] it's 폴더")
    make(r + "/가 [1화]'s.mp4")
    write(r + "/가 [1화]'s.srt", srt("한글 자막 ABC"), "cp949")
    make(r + "/나 스미.mkv")
    write(r + "/나 스미.smi", "<SAMI><BODY><SYNC Start=1000><P Class=KRCC>스미 자막<SYNC Start=3000><P Class=KRCC>&nbsp;</BODY></SAMI>", "cp949")
    make(r + "/하위/다 홀수크기.mkv", "testsrc2=size=641x361:rate=25", args=("-pix_fmt", "yuv444p"))
    ff("-i", r + "/가 [1화]'s.mp4", "-c:v", "libx264", "-crf", 45, "-c:a", "aac", "-b:a", "24k", r + "/라 이미작음.mp4")
    write(r + "/마 손상.mp4", "broken" * 999)
    digest = lambda: {f: hashlib.md5(open(f, "rb").read()).hexdigest()
                      for f in glob.glob(os.path.join(glob.escape(r), "**", "*"), recursive=True)
                      if os.path.isfile(f) and core.OUTPUT_DIR_NAME not in f}
    before, jobs = digest(), core.scan(r)
    check("스캔 5개", len(jobs) == 5, jobs)
    for codec, fast, mode in (("h264", False, "hard"), ("h265", True, "soft")):
        prog = []
        cb = lambda e, **k: prog.append(k["overall"]) if e == "progress" else None
        go = lambda skip: core.run_batch(jobs, "balanced", mode, threading.Event(), cb, skip, sub_font=FONT, codec=codec, fast=fast)
        s = go(False)
        check(f"일괄 {codec}: 성공 3·원본복사 1·실패 1", (s["ok"], s["copied"], s["error"]) == (3, 1, 1), s)
        check(f"일괄 {codec}: 진행률이 뒤로 가지 않음", prog == sorted(prog))
        for j in jobs[:]:
            if os.path.basename(j.video)[0] in "라마":
                continue
            ext = ".mkv" if j.subtitle and mode == "soft" else ".mp4"
            o = os.path.join(j.out_dir, j.out_base + ext)
            i = info_of(o)
            check(f"일괄 {codec}: {os.path.basename(o)}",
                  i["v"]["codec_name"] == {"h264": "h264", "h265": "hevc"}[codec] and i["v"]["pix_fmt"] == "yuv420p"
                  and len(i["s"]) == (ext == ".mkv") and abs(i["dur"] - 4) < .2 and plays_clean(o)
                  and (codec == "h264" or ext == ".mkv" or i["v"]["codec_tag_string"] == "hvc1"), i)
        s = go(True)
        check(f"일괄 {codec}: 재실행 시 건너뛰기", s["skipped"] == 4, s)
    check("압축완료 폴더는 다시 찾지 않음", len(core.scan(r)) == 5)
    check("원본 그대로", digest() == before)
    check("작업 중 찌꺼기 없음", not leftovers(r))


def test_folders(d):
    """여러 폴더: 겹치거나 같은 폴더를 넣어도 영상이 두 번 처리되지 않아야 한다"""
    a, a2, b, c = (os.path.join(d, *p) for p in (("드라마",), ("드라마", "1화"), ("드라마2",), ("다른곳", "드라마")))
    for p in (a, a2, b, c):
        os.makedirs(p)
        write(os.path.join(p, "영상.mp4"), "x")
    f, r = core.add_folder([], a2)
    f, r1 = core.add_folder(f, a2 + os.sep)
    check("같은 폴더는 한 번만", (r, r1, f) == ("added", "already", [a2]), f)
    f, r = core.add_folder(f, a)
    check("상위 폴더를 넣으면 하위 폴더를 합침", (r, f) == ("merged", [a]), f)
    check("하위 폴더는 이미 포함", core.add_folder(f, a2)[1] == "already")
    f, r = core.add_folder(f, b)
    check("이름이 비슷한 폴더(드라마/드라마2)는 따로", (r, f) == ("added", [a, b]), f)
    check("폴더 이름 표시", core.folder_names([a, b]) == ["드라마", "드라마2"] and core.folder_names([a, c])[1] == "드라마 (다른곳)"
          and core.folder_names([os.path.join("x", "p", "드"), os.path.join("y", "p", "드")])[0] == os.path.join("x", "p", "드"))
    vids = [j.video for x in f for j in core.scan(x)]
    check("영상이 겹치지 않음", len(vids) == 3 == len(set(vids)), vids)


def test_detail(d):
    """자세한 결과: 실제 파일과 맞는지, 작업기록.txt에도 남는지"""
    a = make(d + "/가.mp4", "testsrc2=size=1280x960:rate=25", crf=5)
    write(d + "/가.srt", srt("자막"))
    ff("-i", a, "-c:v", "libx264", "-crf", 48, "-c:a", "aac", "-b:a", "24k", d + "/나.mp4")
    write(d + "/다.mp4", "broken")
    got = []
    cb = lambda e, **k: got.append(k["detail"]) if e == "done" else None
    go = lambda: core.run_batch(core.scan(d), "small", "soft", threading.Event(), cb, True, codec="h265", fast=True)
    go()
    x, o = got[0], info_of(d + "/압축완료/가.mkv")
    check("자세한 결과: 용량이 실제 파일과 같음", (x["src"]["size"], x["out"]["size"]) == (os.path.getsize(a), o["size"]), x)
    lines = core.detail_lines(x)
    check("자세한 결과: 형식·크기·자막·설정", all(any(w in l for l in lines) for w in (
        "H.264 → H.265", "1280x960 → 960x720", "0개 → 1개", "빠른 변환", "감소", "걸린 시간", "1초당 화면 수: 25 (그대로)")), lines)
    check("자세한 결과: 원본 복사는 변화 없음", got[1]["status"] == "copied" and core.fmt_saved(core.saved_percent(got[1])) == "변화 없음", got[1])
    check("자세한 결과: 실패도 처리", got[2]["status"] == "error" and core.saved_percent(got[2]) is None, got[2])
    text = open(d + "/압축완료/작업기록.txt", encoding="utf-8").read()
    check("작업기록.txt에 자세한 내용", "- 영상 형식: H.264 → H.265" in text and "- 화면 데이터 양" in text, text)
    got.clear()
    go()
    check("자세한 결과: 건너뛴 영상도 용량 비교", got[0]["status"] == "skipped" and got[0]["out"]["size"] == o["size"], got[0])


def test_hardsub(d):
    """하드서브 글자가 실제로 화면에 보이는지"""
    v = make(d + "/자막.mp4", "color=blue:size=640x360:rate=25", crf=20)
    write(d + "/자막.srt", srt("한글 자막 시험 ABC"))
    for codec in ("h264", "h265"):
        o = run(v, codec=codec)[2]
        n = [sum(b > 200 for b in gray(o, t)) for t in (0.4, 2)]
        check(f"하드서브 새겨짐 {codec}", n[0] < 10 and n[1] > 60, n)


def test_embedded(d):
    """영상 안에 원래 들어 있던 자막·글꼴·챕터"""
    ko, en = write(d + "/ko.txt", srt("내장 한국어")), write(d + "/en.txt", srt("Embedded English"))
    srts = [shutil.copy(ko, d + "/ko.srt"), shutil.copy(en, d + "/en.srt")]
    chap = write(d + "/chap.txt", ";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={a}\nEND={a + 2000}\ntitle=장면\n" for a in (0, 2000)))
    lang = ("-c:s", "srt", "-metadata:s:s:0", "language=kor", "-metadata:s:s:1", "language=eng", "-disposition:s:0", "default")
    v = d + "/v"
    two = make(v + "/두개.mkv", inner=srts, args=lang, chapters=chap)
    ass = make(v + "/글꼴.mkv", inner=srts[:1], chapters=chap, args=(
        "-c:s", "ass", "-attach", FONT, "-metadata:s:t", "mimetype=font/otf", "-metadata:s:t", "filename=그림일기.otf"))
    mp4 = make(v + "/엠피포.mp4", inner=srts[:1], args=("-c:s", "mov_text"), chapters=chap)
    pair = make(v + "/짝있음.mkv", inner=srts, args=lang, chapters=chap)
    write(v + "/짝있음.srt", srt("바깥 자막"))
    s, m, o = run(two)
    i = info_of(o)
    check("내장 자막 2개·언어·챕터 유지", o.endswith(".mkv") and [x["tags"]["language"] for x in i["s"]] == ["kor", "eng"]
          and "내장 한국어" in sub_text(o) and i["c"] == 2 and "유지" in m, (m, i))
    i = info_of(run(ass)[2])
    check("ASS와 자막용 글꼴 유지", i["s"][0]["codec_name"] == "ass" and i["t"][0]["tags"]["filename"] == "그림일기.otf", i)
    o = run(mp4, codec="h265")[2]
    i = info_of(o)
    check("mp4 자막은 mp4 그대로", o.endswith(".mp4") and i["s"][0]["codec_name"] == "mov_text" and "내장 한국어" in sub_text(o), i)
    s, m, o = run(pair)
    i = info_of(o)
    check("하드서브: 내장 자막 빼고 안내", o.endswith(".mp4") and not i["s"] and "겹치지 않도록" in m and i["c"] == 2, m)
    for preset in ("balanced", "copy"):
        o = run(pair, preset, "soft")[2]
        i = info_of(o)
        check(f"소프트서브 {preset}: 새 자막이 기본, 내장 자막도 유지", "바깥" in sub_text(o) and "내장" in sub_text(o, 1)
              and [x["disposition"]["default"] for x in i["s"]] == [1, 0, 0] and i["c"] == 2 and plays_clean(o), i["s"])
    real = core.plan_embedded
    core.plan_embedded = lambda *a: {**real(*a), "subs": [(99, "copy")]}
    try:
        s, m, o = run(two)
    finally:
        core.plan_embedded = real
    check("내장 자막이 문제면 빼고 다시 시도", s == "ok" and "넣지 못함" in m, m)


def test_copy_mode(d):
    """압축 안 함(자막만 넣기)"""
    a = make(d + "/영상.mp4")
    write(d + "/영상.srt", srt("새 자막"), "cp949")
    alone = make(d + "/혼자.mp4")
    ff("-i", a, "-c:v", "mpeg4", "-bf", 2, "-c:a", "libmp3lame", d + "/옛날.avi")
    write(d + "/옛날.smi", "<SAMI><BODY><SYNC Start=1000><P Class=KRCC>옛날 자막<SYNC Start=3000><P Class=KRCC>&nbsp;</BODY></SAMI>", "cp949")
    raw = lambda p: ff("-i", p, "-map", "0:v:0", "-c", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "h264", "-")
    s, m, o = run(a, "copy", "hard")
    check("자막만 넣기: 화질 그대로(영상 데이터가 원본과 동일)", s == "ok" and o.endswith(".mkv") and raw(a) == raw(o)
          and "새 자막" in sub_text(o) and "화질 그대로" in m, m)
    check("자막만 넣기: 소리도 그대로", info_of(o)["a"][0]["codec_name"] == "aac" and abs(info_of(o)["dur"] - 4) < .2)
    s, m, o = run(d + "/옛날.avi", "copy")
    i = info_of(o)
    check("자막만 넣기: 옛날 avi", s == "ok" and i["v"]["codec_name"] == "mpeg4" and "옛날 자막" in sub_text(o) and abs(i["dur"] - 4) < .3, (m, i))
    s, m, o = run(alone, "copy")
    check("자막만 넣기: 자막 없으면 건너뜀", s == "skipped" and "자막이 없어" in m, m)


def test_audio(d):
    """소리: 입체 음향은 용량을 더 준다"""
    v = d + "/입체.mkv"
    ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=6", "-f", "lavfi", "-i",
       "aevalsrc=" + "|".join(f"0.3*(random({n})-0.5)" for n in range(6)) + ":c=5.1:s=48000:d=6",  # 여섯 스피커에 서로 다른 소리
       "-f", "lavfi", "-i", "aevalsrc=0.3*(random(0)-0.5)|0.3*(random(1)-0.5):c=stereo:s=48000:d=6",
       "-map", 0, "-map", 1, "-map", 2, "-c:v", "libx264", "-crf", 5, "-c:a", "ac3", "-b:a", "448k", v)
    cmd = core.build_command(FFMPEG, job_for(v), core.probe(FFPROBE, v), "balanced", "hard", None, None, False, d + "/x.mp4")
    check("소리 용량 설정: 5.1채널 384k, 2채널 128k", cmd[cmd.index("-b:a:0") + 1] == "384k" and cmd[cmd.index("-b:a:1") + 1] == "128k", cmd)
    a = info_of(run(v)[2])["a"]
    size = [sum(int(x) for x in subprocess.run([FFPROBE, "-v", "error", "-select_streams", f"a:{n}", "-show_entries", "packet=size", "-of", "csv=p=0",
            glob.glob(d + "/압축완료/입체.*")[0]], capture_output=True, text=True).stdout.replace(",", "").split()) * 8 / 6000 for n in (0, 1)]
    check(f"5.1채널 {size[0]:.0f}k / 2채널 {size[1]:.0f}k", [x["channels"] for x in a] == [6, 2] and size[0] > 300 and size[1] < 160, size)


def test_size_limit(d):
    """이미 작게 압축된 영상에 자막을 새겨도 크게 불어나지 않는지"""
    v = d + "/작은영상.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=30,noise=alls=20:allf=t",
       "-f", "lavfi", "-i", "sine=duration=30", "-c:v", "libx264", "-b:v", "600k", "-c:a", "aac", v)
    write(d + "/작은영상.srt", srt("자막"))
    base = os.path.getsize(v)
    for codec in ("h264", "h265"):
        o = run(v, codec=codec)[2]
        check(f"용량 상한 {codec}: 원본의 {os.path.getsize(o) / base:.2f}배", os.path.getsize(o) < base * 1.2)


def test_precheck(d):
    """자막 없는 긴 영상: 줄지 않을 영상은 미리 알아내 바로 복사"""
    noise = "testsrc2=size=320x180:rate=25:duration=200,noise=alls=20:allf=t"
    small, big = d + "/s/줄지않음.mp4", d + "/b/줄어듦.mp4"
    for p, enc in ((small, ("-b:v", "150k", "-preset", "veryfast")), (big, ("-crf", 5, "-preset", "ultrafast"))):
        os.makedirs(os.path.dirname(p))
        ff("-f", "lavfi", "-i", noise, "-f", "lavfi", "-i", "sine=duration=200", "-c:v", "libx264", *enc, "-c:a", "aac", p)
    s, m, o = run(small)
    check("줄지 않는 영상은 미리 검사로 복사", s == "copied" and "미리 검사" in m
          and open(o, "rb").read() == open(small, "rb").read(), m)
    s, m, o = run(big)
    check("줄어드는 영상은 정상 압축", s == "ok" and abs(info_of(o)["dur"] - 200) < .3, m)
    ev = threading.Event()
    threading.Timer(.4, ev.set).start()
    try:
        run(small, cancel=ev)
        check("미리 검사 중 취소", False)
    except core.Cancelled:
        check("미리 검사 중 취소", not leftovers(d))


def test_hdr(d):
    """HDR(PQ) 영상은 일반 색으로 바꾸고, 새긴 자막 밝기도 정상인지"""
    v = d + "/hdr.mkv"
    ff("-f", "lavfi", "-i", "color=0x606060:size=640x360:rate=25:duration=4", "-vf",
       "format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv,zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt2020:t=smpte2084:m=bt2020nc:r=limited,format=yuv420p10le",
       "-c:v", "libx265", "-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc", v)
    write(d + "/hdr.srt", srt("자막 ABC"))
    check("시험 영상이 HDR임", info_of(v)["v"].get("color_transfer") == "smpte2084", info_of(v)["v"])
    s, m, o = run(v)
    i = info_of(o)["v"]
    y = gray(o, 0.4)
    mid = sorted(y)[len(y) // 2]
    check(f"HDR → 일반 색 (회색 밝기 {mid})", i.get("color_transfer") == "bt709" and i["pix_fmt"] == "yuv420p"
          and 75 < mid < 125 and "일반 색" in m, (mid, m, i.get("color_transfer")))
    check("HDR 영상의 자막도 보임", sum(b > 200 for b in gray(o, 2)) > 60)
    ff("-i", v, "-c", "copy", "-bsf:v", "hevc_metadata=colour_primaries=2:matrix_coefficients=2", d + "/정보부족.mkv")
    s, m, o = run(d + "/정보부족.mkv")
    check("색 정보가 일부 빠진 HDR도 변환", s == "ok" and "일반 색" in m, m)
    s, m, o = run(v, "copy")
    check("자막만 넣기는 HDR 유지", info_of(o)["v"].get("color_transfer") == "smpte2084", m)


def test_gpu(d):
    """그래픽카드 변환: 카드가 없는 컴퓨터에서는 자동으로 일반 방식, 있으면 실제로 변환"""
    v = make(d + "/영상.mp4")
    write(d + "/영상.srt", srt("자막"))
    g = core.check_gpu(FFMPEG)
    bad = [w for w in ("Unrecognized option", "Option not found", "Error setting option", "Unable to parse") if w in g["log"]]
    check(f"그래픽카드 확인 (H.264 {g['h264']}, H.265 {g['h265']})", not bad and (g["h265"] or g["why"]), g)
    for codec, want in (("h264", "h264"), ("h265", "hevc")):
        det = {}
        s, m, o = run(v, codec=codec, gpu=True, detail=det)
        i = info_of(o)
        check(f"그래픽카드 {codec}: 안 되면 일반 방식으로 완료", s == "ok" and i["v"]["codec_name"] == want and det["gpu"] == g[codec]
              and ("그래픽카드 변환" if g[codec] else "일반 방식으로 변환") in m and plays_clean(o), m)
    real = core.gpu_args   # 카드가 있는 것처럼: 다른 압축기로 바꿔 끼워 나머지 과정을 확인
    core.gpu_args = lambda c, p: ["-c:v", "libx265" if c == "h265" else "libx264", "-preset", "ultrafast", "-qp", "30"]
    try:
        det = {}
        s, m, o = run(v, codec="h265", gpu=True, fast=True, detail=det)
    finally:
        core.gpu_args = real
    i = info_of(o)
    check("그래픽카드 성공 시 표시와 mp4 태그", det["gpu"] and "그래픽카드 변환" in m and "빠른" not in m
          and i["v"]["codec_tag_string"] == "hvc1", m)


def test_color_space(d):
    """FFmpeg 7.1 이상이 처리하지 못하는 색 표시(bt2020c)가 붙은 영상 (실제 사용자 오류)"""
    v = d + "/색표시.mkv"
    ff("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=4", "-f", "lavfi", "-i", "sine=duration=4", "-vf",
       "format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=bt709:colorspace=bt2020c:range=tv", "-c:v", "libx265",
       "-x265-params", "log-level=error:colorprim=bt2020:transfer=bt709:colormatrix=bt2020c", "-c:a", "aac", v)
    shutil.copy(v, d + "/자막없음.mkv")
    write(d + "/색표시.srt", srt("한글 자막"))
    check("시험 영상의 색 표시가 bt2020c", info_of(v)["v"].get("color_space") == "bt2020c", info_of(v)["v"])
    for codec, preset, name in (("h264", "balanced", v), ("h265", "small", v), ("h265", "balanced", d + "/자막없음.mkv")):
        try:
            s, m, o = run(name, preset, codec=codec)
            i = info_of(o)
            check(f"색 표시 bt2020c {codec}/{preset}/{os.path.basename(name)}", s in ("ok", "copied") and abs(i["dur"] - 4) < .2 and plays_clean(o), m)
        except core.UserError as e:
            check(f"색 표시 bt2020c {codec}/{preset}/{os.path.basename(name)}", False, e.detail[-400:])
    probe = core.probe   # ffprobe가 색 표시를 알려 주지 않는 경우를 흉내
    core.probe = lambda *a: (lambda i: dict(i, video=[dict(i["video"][0], color_space=None)]))(probe(*a))
    try:
        s, m, o = run(v)   # 미리 알아채지 못해도 다시 시도해서 성공해야 한다
        check("색 표시 문제를 미리 몰라도 다시 시도", s == "ok" and plays_clean(o), m)
    except core.UserError as e:
        check("색 표시 문제를 미리 몰라도 다시 시도", False, e.detail[-400:])
    finally:
        core.probe = probe


def test_misc(d):
    v = make(d + "/큰영상.mp4", "testsrc2=size=1280x960:rate=25", dur=6)
    ev = threading.Event()
    threading.Timer(.3, ev.set).start()
    try:
        run(v, "high", codec="h265", cancel=ev)
        check("취소", False)
    except core.Cancelled:
        check("취소하면 찌꺼기 없음", not os.listdir(d + "/압축완료"))
    check("최대 줄이기는 720p", info_of(run(v, "small", fast=True)[2])["v"]["height"] == 720)
    s = core.plan_embedded({"subs": [{"codec_name": "hdmv_pgs_subtitle", "index": 2}, {"index": 3}], "fonts": []}, False, "hard")
    check("그림형 자막 유지·모르는 자막 안내", s["subs"] == [(2, "copy")] and "1개는 옮길 수 없는" in s["note"], s)
    with core.keep_awake() as k:
        if os.name == "nt":
            r = subprocess.run(["powercfg", "/requests"], capture_output=True)
            text = (r.stdout + r.stderr).decode("mbcs", "replace").lower()
            check("변환 중 절전 막기", k.ok and (r.returncode != 0 or "python" in text), text[:500])
    if os.name == "nt" and r.returncode == 0:
        text = subprocess.run(["powercfg", "/requests"], capture_output=True).stdout.decode("mbcs", "replace").lower()
        check("끝나면 절전 허용", "python" not in text, text[:500])


def main():
    tests = [v for k, v in globals().items() if k.startswith("test_")]
    if len(sys.argv) > 1:
        tests = [t for t in tests if any(a in t.__name__ for a in sys.argv[1:])]
    root = tempfile.mkdtemp(prefix="vsm_test_")

    def one(t):
        d = os.path.join(root, t.__name__)
        os.makedirs(d)
        t0 = time.time()
        try:
            t(d)
        except Exception as e:
            check(t.__name__, False, repr(e) + " " + getattr(e, "detail", "")[-600:])
        print(f"      ({t.__name__} {time.time() - t0:.0f}초)", flush=True)
    try:
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(one, tests))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    bad = [n for n, ok in results if not ok]
    print(f"\n엔진 시험: 통과 {len(results) - len(bad)}개, 실패 {len(bad)}개", bad or "")
    return 1 if bad or not results else 0


if __name__ == "__main__":
    sys.exit(main())
