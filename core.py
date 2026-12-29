# -*- coding: utf-8 -*-
"""영상 자막 합병기 - 핵심 변환 로직 (화면과 분리되어 있어 단독 테스트 가능)"""
import os
import re
import sys
import json
import html
import glob
import time
import struct
import shutil
import tempfile
import threading
import subprocess
from dataclasses import dataclass
from datetime import datetime

OUTPUT_DIR_NAME = "압축완료"
LOG_FILE_NAME = "작업기록.txt"
TEMP_MARK = ".작업중"
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm",
              ".m4v", ".ts", ".mpg", ".mpeg", ".3gp"}
SUB_EXTS = [".srt", ".ass", ".ssa", ".smi", ".sami"]  # 앞쪽이 우선순위 높음
KOREAN_LANG_TAGS = {"ko", "kor", "kr", "korean", "한글", "한국어"}

NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # 검은 콘솔창 숨김

# 프로그램 폴더: 소스로 실행하면 이 파일이 있는 폴더, 실행 파일(.exe)로 묶으면 .exe가 있는 폴더
APP_DIR = (os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False)
           else os.path.dirname(os.path.abspath(__file__)))
FONTS_DIR = os.path.join(APP_DIR, "fonts")          # 화면/자막용 폰트를 넣어 두는 폴더
FONT_EXTS = (".otf", ".ttf")
DEFAULT_FONT_FAMILY = "Hakgyoansim Geurimilgi OTF R"  # 기본 폰트 (학교안심 그림일기 OTF R)
DEFAULT_FONT_HINTS = ("hakgyoansim geurimilgi", "학교안심 그림일기")
FALLBACK_SUB_FAMILY = "Malgun Gothic"

PRESETS = {
    "high":     {"label": "고화질 압축",      "crf": 20, "preset": "slow",   "abr": "192k", "max_h": None},
    "balanced": {"label": "추천 균형 압축",   "crf": 23, "preset": "medium", "abr": "128k", "max_h": None},
    "small":    {"label": "최대 용량 줄이기", "crf": 28, "preset": "medium", "abr": "96k",  "max_h": 720},
}
# 영상 형식(코덱). H.265는 같은 화질에서 용량이 더 작지만 느리고, 오래된 기기에서 재생이 안 될 수 있다.
# crf 숫자는 형식마다 뜻이 달라서, H.265는 H.264 프리셋과 화질이 비슷해지는 값을 따로 둔다.
CODECS = {
    "h264": {"label": "H.264"},
    "h265": {"label": "H.265", "crf": {"high": 21, "balanced": 24, "small": 28}, "preset": "medium"},
}
DEFAULT_CODEC = "h264"
SUB_MODES = {"hard": "하드서브 (화면에 자막을 새김)", "soft": "소프트서브 (자막 켜기/끄기 가능)"}


class UserError(Exception):
    """사용자에게 그대로 보여줄 쉬운 한국어 오류"""
    def __init__(self, message, detail=""):
        super().__init__(message)
        self.detail = detail


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- FFmpeg 찾기
def find_tool(name):
    exe = name + (".exe" if os.name == "nt" else "")
    here = APP_DIR  # 프로그램 폴더 안의 ffmpeg 폴더를 가장 먼저 사용 (배포판에 포함)
    cands = [os.path.join(here, "ffmpeg", "bin", exe), os.path.join(here, "ffmpeg", exe)]
    w = shutil.which(name)
    if w:
        cands.append(w)
    la = os.environ.get("LOCALAPPDATA", "")
    if la:
        cands.append(os.path.join(la, "Microsoft", "WinGet", "Links", exe))
        cands += sorted(glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages",
                                               "*FFmpeg*", "*", "bin", exe)), reverse=True)
    cands += [os.path.join("C:\\ffmpeg", "bin", exe),
              os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "ffmpeg", "bin", exe)]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


# ---------------------------------------------------------------- 폴더 탐색
@dataclass
class Job:
    video: str
    subtitle: object  # str 또는 None
    out_dir: str
    out_base: str     # 확장자 없는 결과 파일 이름

    @property
    def has_sub(self):
        return bool(self.subtitle)

    @property
    def kind_label(self):
        return "자막 합병+압축" if self.subtitle else "압축만"


def _match_subtitle(stem, subs):
    s = stem.lower()
    exact = [f for f in subs if os.path.splitext(f)[0].lower() == s]
    if exact:
        exact.sort(key=lambda f: SUB_EXTS.index(os.path.splitext(f)[1].lower()))
        return exact[0]
    # "영상.ko.srt" 같은 언어 표시가 붙은 자막
    tagged = []
    for f in subs:
        fs = os.path.splitext(f)[0]
        if fs.lower().startswith(s + "."):
            tag = fs[len(s) + 1:].lower()
            if tag and "." not in tag and len(tag) <= 8:
                tagged.append((0 if tag in KOREAN_LANG_TAGS else 1,
                               SUB_EXTS.index(os.path.splitext(f)[1].lower()), f))
    if tagged:
        tagged.sort()
        return tagged[0][2]
    return None


def is_output_folder(path):
    return os.path.basename(os.path.normpath(path)) == OUTPUT_DIR_NAME


def scan(folder):
    """폴더(하위 폴더 포함)에서 영상을 찾아 Job 목록을 만든다. '압축완료' 폴더는 제외."""
    jobs = []
    if is_output_folder(folder):
        return jobs
    for root, dirs, files in os.walk(folder):
        # '압축완료' 폴더는 들어가지 않음 (결과물 재작업 방지)
        dirs[:] = sorted(d for d in dirs if d != OUTPUT_DIR_NAME)
        files = sorted(files)
        videos = [f for f in files if os.path.splitext(f)[1].lower() in VIDEO_EXTS and TEMP_MARK not in f]
        subs = [f for f in files if os.path.splitext(f)[1].lower() in SUB_EXTS]
        stem_count = {}
        for v in videos:
            k = os.path.splitext(v)[0].lower()
            stem_count[k] = stem_count.get(k, 0) + 1
        for v in videos:
            stem, ext = os.path.splitext(v)
            sub = _match_subtitle(stem, subs)
            base = stem if stem_count[stem.lower()] == 1 else f"{stem}_{ext[1:].lower()}"
            jobs.append(Job(video=os.path.join(root, v),
                            subtitle=os.path.join(root, sub) if sub else None,
                            out_dir=os.path.join(root, OUTPUT_DIR_NAME),
                            out_base=base))
    return jobs


# ---------------------------------------------------------------- 자막 처리
def read_text_auto(path):
    """자막 글자 인코딩을 자동으로 알아내서 읽는다. (UTF-8 / CP949(EUC-KR) / UTF-16)"""
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace"), "UTF-8"
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16", "replace"), "UTF-16"
    if len(data) > 8 and data[1::2].count(0) > len(data) // 4:
        return data.decode("utf-16-le", "replace"), "UTF-16"
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp949"), "CP949(EUC-KR)"
    except UnicodeDecodeError:
        return data.decode("cp949", "replace"), "CP949(EUC-KR, 일부 글자 손상)"


_SYNC_RE = re.compile(r"<\s*sync\b[^>]*?\bstart\s*=\s*[\"']?\s*(-?\d+)[^>]*>", re.I)
_P_RE = re.compile(r"<\s*p\b([^>]*)>", re.I)
_CLASS_RE = re.compile(r"class\s*=\s*[\"']?([\w-]+)", re.I)


def _fmt_srt_time(ms):
    ms = max(0, int(ms))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _clean_smi_text(t):
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"[\r\n]+", "", t)
    t = re.sub(r"<\s*br\s*/?\s*>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t).replace("\xa0", " ")
    lines = [ln.strip() for ln in t.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def smi_to_srt(text):
    """SAMI(.smi) 자막을 SRT 글자로 변환. 여러 언어가 있으면 한국어를 고른다."""
    syncs = list(_SYNC_RE.finditer(text))
    if not syncs:
        return "", 0
    classes = []
    for m in _P_RE.finditer(text):
        c = _CLASS_RE.search(m.group(1))
        if c and c.group(1).upper() not in classes:
            classes.append(c.group(1).upper())
    want = None
    for c in classes:
        if "KR" in c or "KO" in c:
            want = c
            break
    if want is None and classes:
        want = classes[0]

    entries = []
    for i, m in enumerate(syncs):
        end_pos = syncs[i + 1].start() if i + 1 < len(syncs) else len(text)
        chunk = text[m.end():end_pos]
        chunk = re.split(r"<\s*/\s*body\s*>", chunk, flags=re.I)[0]
        ps = list(_P_RE.finditer(chunk))
        if ps:
            picked = None
            for j, p in enumerate(ps):
                c = _CLASS_RE.search(p.group(1))
                cls = c.group(1).upper() if c else None
                if want is None or cls == want or cls is None:
                    seg_end = ps[j + 1].start() if j + 1 < len(ps) else len(chunk)
                    picked = chunk[p.end():seg_end]
                    if cls == want:
                        break
            if picked is None:
                continue  # 다른 언어(예: 영어) 줄은 무시 → 한국어 대사의 끝 시간에 영향 없음
            body = picked
        else:
            body = chunk
        entries.append((int(m.group(1)), _clean_smi_text(body)))

    out, n = [], 0
    for i, (start, txt) in enumerate(entries):
        if not txt:
            continue
        nxt = [s for s, _ in entries[i + 1:] if s > start]
        end = nxt[0] if nxt else start + 3000
        n += 1
        out.append(f"{n}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{txt}\n")
    return "\n".join(out), n


def prepare_subtitle(sub_path, workdir):
    """자막을 작업 폴더에 영어 이름(UTF-8)으로 복사/변환. 반환: (파일명, 형식, 설명)"""
    ext = os.path.splitext(sub_path)[1].lower()
    try:
        text, enc = read_text_auto(sub_path)
    except OSError as e:
        raise UserError("자막 파일을 열 수 없습니다.", str(e))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if ext in (".smi", ".sami"):
        srt, n = smi_to_srt(text)
        if n == 0:
            raise UserError("SMI 자막에서 대사를 찾지 못했습니다. 자막 파일이 비어 있거나 형식이 잘못되었습니다.")
        name, fmt, note = "sub.srt", "srt", f"SMI→SRT 자동 변환, 글자 인코딩 {enc}, 대사 {n}개"
        text = srt
    elif ext == ".srt":
        if "-->" not in text:
            raise UserError("SRT 자막에 시간 정보가 없습니다. 자막 파일 내용을 확인해 주세요.")
        name, fmt, note = "sub.srt", "srt", f"글자 인코딩 {enc}"
    else:
        if "[events]" not in text.lower():
            raise UserError("ASS/SSA 자막 형식이 올바르지 않습니다.")
        name = "sub" + ext
        fmt, note = "ass", f"글자 인코딩 {enc}"
    with open(os.path.join(workdir, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return name, fmt, note


def _copy_korean_fonts(workdir):
    fonts_src = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
    dst = os.path.join(workdir, "fonts")
    os.makedirs(dst, exist_ok=True)
    found = False
    for fn in ("malgun.ttf", "malgunbd.ttf"):
        p = os.path.join(fonts_src, fn)
        if os.path.isfile(p):
            shutil.copyfile(p, os.path.join(dst, fn))
            found = True
    return found


# ---------------------------------------------------------------- 폰트 파일 처리
def read_font_names(path):
    """폰트 파일(.otf/.ttf/.ttc) 안의 이름표(name 테이블)를 직접 읽는다.
    반환: {"family": 영문 패밀리명, "families": [모든 언어 패밀리명], "postscript": ..., "korean": 한글명}"""
    try:
        with open(path, "rb") as f:
            data = f.read()
        off = 0
        if data[:4] == b"ttcf":
            off = struct.unpack(">I", data[12:16])[0]
        if data[off:off + 4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
            raise ValueError("폰트 파일 형식이 아님")
        num = struct.unpack(">H", data[off + 4:off + 6])[0]
        name_off = None
        for i in range(num):
            rec = off + 12 + 16 * i
            tag, _cs, o, _l = struct.unpack(">4sIII", data[rec:rec + 16])
            if tag == b"name":
                name_off = o
                break
        if name_off is None:
            raise ValueError("이름 정보가 없음")
        _fmt, count, str_off = struct.unpack(">HHH", data[name_off:name_off + 6])
        recs = []
        for k in range(count):
            p = name_off + 6 + 12 * k
            pid, eid, lang, nid, ln, so = struct.unpack(">HHHHHH", data[p:p + 12])
            raw = data[name_off + str_off + so:name_off + str_off + so + ln]
            if pid in (0, 3):
                s = raw.decode("utf-16-be", "replace")
            elif pid == 1 and eid == 0:
                s = raw.decode("mac_roman", "replace")
            else:
                continue
            recs.append((pid, lang, nid, s.strip("\x00 ")))
    except (OSError, ValueError, struct.error) as e:
        raise UserError("폰트 파일을 읽을 수 없습니다. 올바른 .otf / .ttf 파일인지 확인해 주세요.", repr(e))

    def pick(nid, lang=None):
        for pid, lg, n, s in recs:
            if n == nid and pid == 3 and (lang is None or lg == lang) and s:
                return s
        for pid, lg, n, s in recs:
            if n == nid and s and lang is None:
                return s
        return None
    family = pick(1, 0x409) or pick(1)
    if not family:
        raise UserError("폰트 파일에서 글꼴 이름을 찾지 못했습니다.")
    fams = []
    for pid, lg, n, s in recs:
        if n == 1 and pid == 3 and s and s not in fams:
            fams.append(s)
    if family not in fams:
        fams.insert(0, family)
    return {"family": family, "families": fams, "postscript": pick(6, 0x409) or pick(6),
            "korean": pick(1, 0x412), "style": pick(2, 0x409) or pick(2)}


def font_label(path):
    """화면에 보여줄 폰트 이름 (한글 이름이 있으면 함께)"""
    try:
        n = read_font_names(path)
    except UserError:
        return os.path.basename(path)
    return f"{n['korean']} ({n['family']})" if n["korean"] and n["korean"] != n["family"] else n["family"]


def list_font_files(folder=FONTS_DIR):
    try:
        return sorted(os.path.join(folder, f) for f in os.listdir(folder)
                      if os.path.splitext(f)[1].lower() in FONT_EXTS)
    except OSError:
        return []


def find_default_font_file():
    """기본 폰트(학교안심 그림일기) 파일을 찾는다: 프로그램 fonts 폴더 → 내 PC에 설치된 폰트"""
    dirs = [FONTS_DIR,
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
            os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")]
    for d in dirs:
        for p in list_font_files(d):
            base = os.path.basename(p).lower().replace("_", " ").replace("-", " ")
            if any(h in base for h in DEFAULT_FONT_HINTS):
                return p
    for p in list_font_files(FONTS_DIR):  # 파일 이름이 달라도 글꼴 이름으로 확인
        try:
            n = read_font_names(p)
            if any(h in f.lower() for f in n["families"] for h in DEFAULT_FONT_HINTS):
                return p
        except UserError:
            pass
    return None


_UNSAFE_FONT_CHARS = set("',:\\[];=\"")


def font_family_for_ffmpeg(path):
    """FFmpeg 자막 필터에 넣을 수 있는 정확한 패밀리 이름"""
    n = read_font_names(path)
    for fam in n["families"]:
        if not (set(fam) & _UNSAFE_FONT_CHARS):
            return fam, n
    raise UserError("이 폰트는 이름에 특수문자가 들어 있어 자막에 쓸 수 없습니다. 다른 폰트를 골라 주세요.")


def _install_sub_font(font_path, workdir):
    """선택한 폰트를 작업 폴더의 fonts 안에 영어 이름으로 복사 (윈도우에 설치하지 않아도 됨)"""
    dst_dir = os.path.join(workdir, "fonts")
    os.makedirs(dst_dir, exist_ok=True)
    try:
        shutil.copyfile(font_path, os.path.join(dst_dir, "subfont" + os.path.splitext(font_path)[1].lower()))
    except OSError as e:
        raise UserError("선택한 자막 폰트 파일을 열 수 없습니다. (이동되었거나 삭제됨)", str(e))


def hardsub_filter(sub_name, family, fonts_dir_ok):
    opt = f"subtitles=filename={sub_name}"
    if fonts_dir_ok:
        opt += ":fontsdir=fonts"
    if family:
        opt += f":force_style='FontName={family}'"
    return opt


_FONTSELECT_RE = re.compile(r"fontselect: \((.*?), \d+, \d+\) -> ([^,\r\n]+)")


def check_sub_font(font_path, ffmpeg=None, sample="가나다 한글 ABC 123"):
    """FFmpeg로 실제 한 장면을 그려 보고, 지정한 폰트가 대체 없이 쓰였는지 확인.
    반환: {"ok": bool, "family": .., "used": 실제 사용된 폰트, "missing_glyphs": bool, "log": ..}"""
    ffmpeg = ffmpeg or find_tool("ffmpeg")
    if not ffmpeg:
        raise UserError("FFmpeg 프로그램을 찾을 수 없습니다.")
    family, names = font_family_for_ffmpeg(font_path)
    work = tempfile.mkdtemp(prefix="vsm_font_")
    try:
        _install_sub_font(font_path, work)
        with open(os.path.join(work, "sub.srt"), "w", encoding="utf-8") as f:
            f.write(f"1\n00:00:00,000 --> 00:00:01,000\n{sample}\n")
        r = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "verbose", "-f", "lavfi",
                            "-i", "color=s=320x120:d=1", "-vf", hardsub_filter("sub.srt", family, True),
                            "-frames:v", "1", "-f", "null", "-"],
                           cwd=work, capture_output=True, creationflags=NO_WINDOW, timeout=60)
        log = r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        raise UserError("폰트 확인 시간이 너무 오래 걸립니다.")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    sel = _FONTSELECT_RE.findall(log)
    used = sel[0][1].strip() if sel else None
    want = {(names.get("postscript") or "").lower(), family.lower()} - {""}
    ok = bool(used) and used.lower() in want
    missing = "not found, selecting one more font" in log
    return {"ok": ok, "family": family, "used": used, "missing_glyphs": missing,
            "log": "\n".join(l for l in log.splitlines() if "font" in l.lower())}


# ---------------------------------------------------------------- FFmpeg 실행
def probe(ffprobe, path):
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-print_format", "json",
                            "-show_format", "-show_streams", path],
                           capture_output=True, creationflags=NO_WINDOW, timeout=120)
    except subprocess.TimeoutExpired:
        raise UserError("영상 정보를 읽는 데 시간이 너무 오래 걸립니다.")
    if r.returncode != 0:
        raise UserError("영상 정보를 읽을 수 없습니다. 파일이 손상되었거나 영상 파일이 아닙니다.",
                        r.stderr.decode("utf-8", "replace"))
    try:
        info = json.loads(r.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise UserError("영상 정보를 해석하지 못했습니다.")
    streams = info.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"
             and not s.get("disposition", {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    # 영상 안에 든 자막 전용 글꼴 (이름·종류 정보가 없으면 mkv에 다시 넣을 수 없어 제외)
    fonts = [s for s in streams if s.get("codec_type") == "attachment"
             and s.get("tags", {}).get("filename") and s.get("tags", {}).get("mimetype")]
    dur = 0.0
    try:
        dur = float(info.get("format", {}).get("duration", 0) or 0)
    except ValueError:
        pass
    if dur <= 0:
        for s in streams:
            try:
                dur = max(dur, float(s.get("duration", 0) or 0))
            except ValueError:
                pass
    return {"video": video, "audio": audio, "subs": subs, "fonts": fonts, "duration": dur, "raw": info}


# 영상 안에 원래 들어 있던 자막 중 mkv에 그대로 옮길 수 있는 것 / 글자만 옮길 수 있는 것
_MKV_COPY_SUBS = {"subrip", "ass", "ssa", "webvtt", "hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle"}
_MKV_TEXT_SUBS = {"mov_text", "text"}


def plan_embedded(info, has_sub, sub_mode):
    """영상 안에 원래 들어 있던 자막을 어떻게 옮길지 정한다.
    반환: {"subs": [(트랙 번호, 저장 방식)], "fonts": [트랙 번호], "ext": 결과 확장자, "note": 안내문}"""
    soft = has_sub and sub_mode == "soft"
    plan = {"subs": [], "fonts": [], "ext": ".mkv" if soft else ".mp4", "note": ""}
    subs = info["subs"]
    if not subs:
        return plan
    if has_sub and not soft:
        # 화면에 새긴 자막과 겹쳐 보이지 않도록 옮기지 않고, 대신 알려 준다
        plan["note"] = (f"영상 안에 있던 자막 {len(subs)}개는 새긴 자막과 겹치지 않도록 넣지 않음"
                        "(함께 남기려면 소프트서브 선택)")
        return plan
    if not soft and all(s.get("codec_name") == "mov_text" for s in subs):
        plan["subs"] = [(s["index"], "copy") for s in subs]  # mp4용 자막은 mp4 그대로
    else:
        for s in subs:
            if s.get("codec_name") in _MKV_COPY_SUBS:
                plan["subs"].append((s["index"], "copy"))
            elif s.get("codec_name") in _MKV_TEXT_SUBS:
                plan["subs"].append((s["index"], "srt"))
        if plan["subs"]:
            plan["ext"] = ".mkv"  # mp4에는 대부분의 자막을 넣을 수 없다
            plan["fonts"] = [s["index"] for s in info["fonts"]]
    n, lost = len(plan["subs"]), len(subs) - len(plan["subs"])
    notes = []
    if n:
        notes.append(f"영상 안에 있던 자막 {n}개 유지")
    if lost:
        notes.append(f"영상 안에 있던 자막 {lost}개는 옮길 수 없는 형식이라 빠짐")
    plan["note"] = ", ".join(notes)
    return plan


_ERROR_MAP = [
    ("Unknown encoder", "이 컴퓨터의 FFmpeg(영상 변환 도구)가 선택한 영상 형식을 지원하지 않습니다. [H.265로 용량 더 줄이기] 체크를 꺼 주세요."),
    ("No space left", "저장 공간(디스크)이 부족합니다."),
    ("Permission denied", "파일에 접근할 권한이 없습니다. 다른 프로그램에서 파일을 열고 있는지 확인해 주세요."),
    ("moov atom not found", "영상 파일이 손상되었거나 끝까지 다운로드되지 않은 파일입니다."),
    ("Invalid data found", "영상 파일이 손상되었거나 지원하지 않는 형식입니다."),
    ("Unable to open", "자막 파일을 처리하지 못했습니다."),
    ("Error initializing filter", "자막 또는 화면 크기를 처리하는 중 문제가 생겼습니다."),
    ("Decoder", "지원하지 않는 영상/소리 형식(코덱)입니다."),
    ("not supported", "지원하지 않는 영상/소리 형식입니다."),
]


def translate_error(text):
    for key, msg in _ERROR_MAP:
        if key.lower() in text.lower():
            return msg
    return "영상 변환 중 알 수 없는 문제가 생겼습니다."


def build_command(ffmpeg, job, info, preset_key, sub_mode, sub_name, sub_fmt, fonts_ok, out_tmp,
                  font_family=None, loglevel="error", codec=DEFAULT_CODEC, embedded=None):
    p = PRESETS[preset_key]
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", loglevel, "-i", job.video]
    soft = bool(sub_name) and sub_mode == "soft"
    is_mp4 = out_tmp.lower().endswith(".mp4")
    emb = embedded or {"subs": [], "fonts": []}
    if soft:
        cmd += ["-i", sub_name]
    vf = []
    if sub_name and sub_mode == "hard":
        # 사용자가 폰트를 지정하면 모든 자막(SRT/SMI/ASS)에 적용, 아니면 SRT만 맑은 고딕(기존 동작)
        fam = font_family or (FALLBACK_SUB_FAMILY if sub_fmt == "srt" else None)
        vf.append(hardsub_filter(sub_name, fam, fonts_ok))
    if p["max_h"]:
        vf.append(f"scale=-2:'trunc(min({p['max_h']},ih)/2)*2'")
    else:
        vf.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    vf.append("format=yuv420p")
    vidx = info["video"][0]["index"]
    cmd += ["-map", f"0:{vidx}"]
    if info["audio"]:
        cmd += ["-map", "0:a"]
    if soft:
        cmd += ["-map", "1:0"]
    for idx, _c in emb["subs"]:
        cmd += ["-map", f"0:{idx}"]
    for idx in emb["fonts"]:
        cmd += ["-map", f"0:{idx}"]
    cmd += ["-vf", ",".join(vf)]
    if codec == "h265":
        c = CODECS["h265"]
        cmd += ["-c:v", "libx265", "-preset", c["preset"], "-crf", str(c["crf"][preset_key]),
                "-x265-params", "log-level=error"]
        if is_mp4:
            cmd += ["-tag:v", "hvc1"]  # 아이폰·맥에서도 mp4가 재생되도록
    else:
        cmd += ["-c:v", "libx264", "-preset", p["preset"], "-crf", str(p["crf"])]
    if info["audio"]:
        cmd += ["-c:a", "aac", "-b:a", p["abr"]]
    if soft:
        cmd += ["-c:s:0", "ass" if sub_fmt == "ass" else "srt",
                "-metadata:s:s:0", "language=kor", "-metadata:s:s:0", "title=한국어",
                "-disposition:s:0", "default"]
    for i, (_idx, c) in enumerate(emb["subs"], start=1 if soft else 0):
        cmd += [f"-c:s:{i}", c]
        if soft:
            cmd += [f"-disposition:s:{i}", "-default"]  # 새로 넣은 자막이 먼저 나오도록
    if emb["fonts"]:
        cmd += ["-c:t", "copy"]
    if is_mp4:
        cmd += ["-movflags", "+faststart"]
    cmd += ["-map_chapters", "0" if embedded else "-1", "-dn", "-progress", "pipe:1", "-nostats", out_tmp]
    return cmd


def _run_ffmpeg(cmd, cwd, duration, cancel_event, on_progress):
    errlog = os.path.join(cwd, "ffmpeg_err.txt")
    with open(errlog, "wb") as ef:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=ef,
                                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)

        def watcher():
            while proc.poll() is None:
                if cancel_event is not None and cancel_event.wait(0.2):
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    return
        threading.Thread(target=watcher, daemon=True).start()
        for raw in proc.stdout:
            line = raw.decode("ascii", "ignore").strip()
            if line.startswith("out_time_us=") and duration > 0:
                v = line.split("=", 1)[1]
                if v.lstrip("-").isdigit():
                    on_progress(min(max(int(v) / 1e6 / duration, 0.0), 1.0))
        rc = proc.wait()
    with open(errlog, "rb") as ef:
        err = ef.read().decode("utf-8", "replace")
    return rc, err


def _mb(n):
    if n < 1024 * 1024:
        return f"{n / 1024:.0f}KB"
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f}GB"
    return f"{n / 1024 / 1024:.1f}MB"


def existing_output(job):
    """이미 만들어진 결과물이 있으면 그 경로"""
    src_ext = os.path.splitext(job.video)[1].lower()
    for ext in (".mp4", ".mkv", src_ext):
        p = os.path.join(job.out_dir, job.out_base + ext)
        if os.path.isfile(p):
            return p
    return None


def process_job(job, preset_key="balanced", sub_mode="hard", cancel_event=None,
                on_progress=lambda f: None, skip_existing=True, tools=None, sub_font=None,
                ffmpeg_log=None, codec=DEFAULT_CODEC):
    """영상 1개 처리. 반환: (상태, 메시지, 결과경로). 상태: ok / copied / skipped
    codec: 영상 형식. "h264"(기본) / "h265"
    sub_font: 하드서브 자막 폰트 파일 경로(.otf/.ttf). None이면 맑은 고딕.
    ffmpeg_log: 리스트를 주면 FFmpeg 상세 로그(폰트 선택 정보 포함)를 담아 준다(검증용)."""
    ffmpeg, ffprobe = tools or (find_tool("ffmpeg"), find_tool("ffprobe"))
    if not ffmpeg or not ffprobe:
        raise UserError("FFmpeg 프로그램을 찾을 수 없습니다.")
    if not os.path.isfile(job.video):
        raise UserError("원본 영상 파일을 찾을 수 없습니다. (이동되었거나 삭제됨)")
    if skip_existing:
        ex = existing_output(job)
        if ex:
            return "skipped", f"이미 결과물이 있어 건너뜀 → {os.path.basename(ex)}", ex

    info = probe(ffprobe, job.video)
    if not info["video"]:
        raise UserError("영상 화면(비디오 트랙)이 없는 파일입니다.")
    try:
        os.makedirs(job.out_dir, exist_ok=True)
    except OSError as e:
        raise UserError("결과 폴더(압축완료)를 만들 수 없습니다. 폴더 권한을 확인해 주세요.", str(e))

    emb = plan_embedded(info, bool(job.subtitle), sub_mode)
    final = os.path.join(job.out_dir, job.out_base + emb["ext"])
    out_tmp = os.path.join(job.out_dir, job.out_base + TEMP_MARK + emb["ext"])
    workdir = tempfile.mkdtemp(prefix="vsm_")
    notes = []
    try:
        sub_name = sub_fmt = None
        fonts_ok = False
        family = None
        if job.subtitle:
            sub_name, sub_fmt, note = prepare_subtitle(job.subtitle, workdir)
            notes.append(note)
            if sub_mode == "hard":
                fonts_ok = _copy_korean_fonts(workdir)  # 지정 폰트에 없는 글자를 위한 예비 한글 폰트
                if sub_font:
                    family, _n = font_family_for_ffmpeg(sub_font)
                    _install_sub_font(sub_font, workdir)
                    fonts_ok = True
                    notes.append(f"자막 폰트 {family}")
        def convert(embedded):
            cmd = build_command(ffmpeg, job, info, preset_key, sub_mode, sub_name, sub_fmt, fonts_ok, out_tmp,
                                font_family=family, loglevel="verbose" if ffmpeg_log is not None else "error",
                                codec=codec, embedded=embedded)
            return _run_ffmpeg(cmd, workdir, info["duration"], cancel_event, on_progress)
        rc, err = convert(emb)
        if rc != 0 and emb["subs"] and not (cancel_event is not None and cancel_event.is_set()):
            # 영상 안의 자막이 망가져서 실패했을 수 있으니, 그 자막 없이 한 번 더 시도
            rc, err = convert(None)
            emb["note"] = f"영상 안에 있던 자막 {len(info['subs'])}개는 문제가 있어 넣지 못함"
        if emb["note"]:
            notes.append(emb["note"])
        if ffmpeg_log is not None:
            ffmpeg_log.append(err)
        if cancel_event is not None and cancel_event.is_set():
            _safe_remove(out_tmp)
            raise Cancelled()
        if rc != 0 or not os.path.isfile(out_tmp) or os.path.getsize(out_tmp) == 0:
            _safe_remove(out_tmp)
            if ffmpeg_log is not None:  # 상세 로그 모드에서는 오류 줄만 골라 번역
                err = "\n".join(l for l in err.splitlines() if "error" in l.lower() or "invalid" in l.lower()) or err
            raise UserError(translate_error(err), err[-3000:])
        # 결과물이 정상인지 다시 확인
        try:
            chk = probe(ffprobe, out_tmp)
            if not chk["video"]:
                raise UserError("결과 파일에 영상이 없습니다.")
        except UserError as e:
            _safe_remove(out_tmp)
            raise UserError("변환된 결과 파일이 손상되었습니다.", getattr(e, "detail", ""))

        src_size, out_size = os.path.getsize(job.video), os.path.getsize(out_tmp)
        if not job.subtitle and out_size >= src_size:
            _safe_remove(out_tmp)
            copy_path = os.path.join(job.out_dir, job.out_base + os.path.splitext(job.video)[1].lower())
            shutil.copy2(job.video, copy_path)
            on_progress(1.0)
            return ("copied", f"이미 충분히 압축된 영상이라 원본을 그대로 복사했습니다 ({_mb(src_size)})",
                    copy_path)
        os.replace(out_tmp, final)
        on_progress(1.0)
        pct = (1 - out_size / src_size) * 100 if src_size else 0
        size_txt = (f"{_mb(src_size)} → {_mb(out_size)}, {pct:.0f}% 감소" if pct >= 0 else
                    f"{_mb(src_size)} → {_mb(out_size)}, 원본이 이미 작게 압축되어 있어 {-pct:.0f}% 늘어남")
        what = ("자막 합병(" + ("하드서브" if sub_mode == "hard" else "소프트서브") + ")+압축") if job.subtitle else "압축"
        msg = f"{what} 완료 ({size_txt})"
        if codec != DEFAULT_CODEC:
            notes.append(CODECS[codec]["label"] + " 형식")
        if notes:
            msg += " · " + ", ".join(notes)
        return "ok", msg, final
    except (UserError, Cancelled):
        _safe_remove(out_tmp)
        raise
    except Exception as e:  # 예상 못 한 문제도 프로그램이 꺼지지 않게
        _safe_remove(out_tmp)
        raise UserError("예상하지 못한 문제가 생겼습니다.", repr(e))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _safe_remove(p):
    try:
        if os.path.isfile(p):
            os.remove(p)
    except OSError:
        pass


def append_log(out_dir, text):
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, LOG_FILE_NAME), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except OSError:
        pass


# ---------------------------------------------------------------- 시간 계산 (경과/남은 시간/완료 예정)
def fmt_duration(sec):
    """초 → '01:15' 또는 '1:02:03'. 잘못된 값(None, 음수, 무한대, NaN)은 '--:--'"""
    try:
        sec = float(sec)
    except (TypeError, ValueError):
        return "--:--"
    if sec != sec or sec in (float("inf"), float("-inf")) or sec < 0:
        return "--:--"
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_clock(ts):
    """시각 → '오후 2:15' (24시간이 넘게 남으면 날짜도 표시)"""
    try:
        t = datetime.fromtimestamp(ts)
    except (TypeError, ValueError, OverflowError, OSError):
        return "--"
    ampm = "오전" if t.hour < 12 else "오후"
    h = t.hour % 12 or 12
    day = "" if t.date() == datetime.now().date() else f"{t.month}/{t.day} "
    return f"{day}{ampm} {h}:{t.minute:02d}"


class TimeEstimator:
    """전체 진행률(0~1)로 경과 시간·남은 시간·완료 예정 시각을 안전하게 계산.
    - 처음 몇 초/1% 미만에서는 '계산 중'(None)으로 둔다 → 0으로 나누기 없음
    - 건너뛴 파일 때문에 진행률이 갑자기 뛰는 것을 피하려고, 실제 변환이 시작된 시점부터 속도를 잰다
    - 숫자가 들쑥날쑥하지 않게 부드럽게 보정"""
    MIN_ELAPSED = 2.0
    MIN_PROGRESS = 0.01

    def __init__(self, now=None):
        self.start = time.time() if now is None else now
        self.base_t = None
        self.base_p = 0.0
        self.progress = 0.0
        self.smoothed = None
        self.last_t = self.start

    def update(self, progress, now=None, active=True):
        now = time.time() if now is None else now
        try:
            progress = float(progress)
        except (TypeError, ValueError):
            return
        if progress != progress:  # NaN
            return
        progress = min(max(progress, 0.0), 1.0)
        if active and self.base_t is None:
            self.base_t, self.base_p = now, progress
        self.progress = max(self.progress, progress)
        self.last_t = now
        rate = self._rate(now)
        if rate:  # 남은 시간이 아니라 '작업 속도'를 부드럽게 → 지연(늦게 따라감) 없이 안정적
            self.smoothed = rate if self.smoothed is None else 0.7 * self.smoothed + 0.3 * rate

    def mark_skip(self, progress):
        """건너뛴/실패한 파일로 진행률이 뛰었을 때: 속도 측정 기준점을 앞으로 옮김"""
        try:
            progress = float(progress)
        except (TypeError, ValueError):
            return
        if progress != progress:
            return
        new = max(self.progress, min(max(progress, 0.0), 1.0))
        jump = new - self.progress
        self.progress = new
        if self.base_t is not None:
            self.base_p += jump  # 뛴 만큼은 '작업 속도'에서 제외

    def _rate(self, now):
        if self.base_t is None:
            return None
        dt, dp = now - self.base_t, self.progress - self.base_p
        if dt < self.MIN_ELAPSED or dp < self.MIN_PROGRESS or dt <= 0:
            return None
        return dp / dt

    def elapsed(self, now=None):
        now = time.time() if now is None else now
        return max(0.0, now - self.start)

    def remaining(self, now=None):
        """남은 초 (계산 중이면 None). 마지막 갱신 뒤 흐른 시간만큼 줄여서 매초 자연스럽게 줄어들게"""
        now = time.time() if now is None else now
        if self.progress >= 1.0:
            return 0.0
        if not self.smoothed or self.smoothed <= 0:
            return None
        est = (1.0 - self.progress) / self.smoothed
        return max(0.0, est - max(0.0, now - self.last_t))

    def finish_time(self, now=None):
        now = time.time() if now is None else now
        r = self.remaining(now)
        return None if r is None else now + r


def run_batch(jobs, preset_key, sub_mode, cancel_event, callback, skip_existing=True, sub_font=None,
              codec=DEFAULT_CODEC):
    """여러 영상을 순서대로 처리. callback(event, **data)로 진행 상황을 알린다."""
    tools = (find_tool("ffmpeg"), find_tool("ffprobe"))
    sizes = []
    for j in jobs:
        try:
            sizes.append(max(os.path.getsize(j.video), 1))
        except OSError:
            sizes.append(1)
    total = float(sum(sizes)) or 1.0
    done = 0.0
    last = [0.0]  # 전체 진행률이 뒤로 가지 않도록
    summary = {"ok": 0, "copied": 0, "skipped": 0, "error": 0, "cancelled": False}
    for i, job in enumerate(jobs):
        if cancel_event.is_set():
            summary["cancelled"] = True
            break
        callback("start", index=i, job=job)

        def prog(f, i=i):
            last[0] = max(last[0], min((done + f * sizes[i]) / total, 1.0))
            callback("progress", index=i, file_fraction=f, overall=last[0])
        name = os.path.basename(job.video)
        try:
            status, msg, out = process_job(job, preset_key, sub_mode, cancel_event, prog,
                                           skip_existing, tools, sub_font=sub_font, codec=codec)
            summary[status] += 1
            append_log(job.out_dir, f"[{ {'ok': '성공', 'copied': '원본복사', 'skipped': '건너뜀'}[status] }] {name}: {msg}")
            callback("done", index=i, status=status, message=msg)
        except Cancelled:
            summary["cancelled"] = True
            append_log(job.out_dir, f"[취소] {name}: 사용자가 작업을 취소했습니다")
            callback("done", index=i, status="cancelled", message="사용자가 취소했습니다")
            break
        except UserError as e:
            summary["error"] += 1
            detail = f"\n    (자세한 기술 정보: {e.detail.strip()[-1500:]})" if e.detail else ""
            append_log(job.out_dir, f"[실패] {name}: {e}{detail}")
            callback("done", index=i, status="error", message=str(e))
        except Exception as e:
            summary["error"] += 1
            append_log(job.out_dir, f"[실패] {name}: 예상하지 못한 문제 ({e!r})")
            callback("done", index=i, status="error", message="예상하지 못한 문제가 생겼습니다.")
        done += sizes[i]
        last[0] = max(last[0], min(done / total, 1.0))
        callback("advance", index=i, overall=last[0], remaining_files=len(jobs) - i - 1)
    callback("finished", summary=summary)
    return summary
