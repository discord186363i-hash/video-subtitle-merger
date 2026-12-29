# -*- coding: utf-8 -*-
"""영상 자막 합병기 - 화면(GUI)"""
import os
import sys
import json
import time
import queue
import threading
import traceback
import webbrowser
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# 아이콘 등 프로그램에 함께 묶인 파일 위치 (.exe로 묶이면 내부 폴더)
RES_DIR = getattr(sys, "_MEIPASS", HERE)

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox

import core

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_DND = True
except Exception:
    HAS_DND = False

try:  # 고해상도 화면에서 글자가 흐리지 않게
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    ctypes = None

APP_TITLE = "영상 자막 합병기"
APP_VERSION = "1.0.3"
RELEASES_URL = "https://github.com/discord186363i-hash/video-subtitle-merger/releases/latest"
LATEST_API = "https://api.github.com/repos/discord186363i-hash/video-subtitle-merger/releases/latest"
STATUS_TEXT = {"ok": "완료", "copied": "완료(원본 복사)", "skipped": "건너뜀",
               "error": "실패", "cancelled": "취소됨"}
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "영상자막합병기")
ERROR_LOG = os.path.join(SETTINGS_DIR, "오류기록.txt")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
FALLBACK_UI_FONT = "Malgun Gothic"
SYSTEM_SUB_FONT_LABEL = "맑은 고딕 (윈도우 기본 글꼴)"

# [옵션 설명] 창의 내용. "#"으로 시작하는 줄은 제목. 숫자는 1080p 영화 장면으로 잰 값(HANDOFF.md 2-10, 2-12)
OPTION_HELP = """# 한눈에 고르기
• 잘 모르겠으면: 둘 다 끄기 (어디서나 잘 재생됩니다)
• 빨리 끝내고 싶으면: 「빠른 변환」만 켜기
• 용량을 가장 줄이고 싶으면: 「H.265」만 켜기
• 용량과 시간을 모두 챙기려면: 둘 다 켜기
• NVIDIA 그래픽카드가 있고 아주 빨리 끝내고 싶으면: 「그래픽카드로 변환」 켜기

# ⚡ 빠른 변환
원리: 영상을 줄이는 방법을 꼼꼼히 찾는 대신, 빨리 찾은 방법으로 바로 줄입니다.
좋은 점: 변환 시간이 절반 정도로 줄어듭니다. (시험: 7.5초 → 3.5초)
아쉬운 점: 파일이 10% 정도 커집니다. (시험: 2.6MB → 2.9MB)
화질: 거의 같습니다. 화질이 비슷해지도록 용량을 조금 더 쓰기 때문입니다.
재생: 영향이 없습니다. 원래 재생되던 기기에서 그대로 재생됩니다.

# 📦 H.265로 용량 더 줄이기
원리: 더 새로운 압축 방식입니다. 화면에서 비슷한 부분을 더 똑똑하게 찾아 한 번만 저장합니다.
좋은 점: 비슷한 화질로 파일이 더 작아집니다. (시험: 추천 균형에서 약 30~36% 더 작음)
아쉬운 점: 변환 시간이 1.3~2배 걸립니다.
재생: 오래된 TV나 일부 PC에서는 재생되지 않을 수 있습니다. 영상 1개로 먼저 시험해 보세요.

# ⚡+📦 둘 다 켜면
H.265의 작은 용량은 거의 그대로이고, H.265만 켰을 때보다 시간이 20% 정도 줄어듭니다.
기본 방식과 비슷한 시간에 파일은 30% 정도 더 작아집니다. 재생이 안 될 수 있는 점은 H.265와 같습니다.

# 🎮 그래픽카드로 변환
원리: NVIDIA 그래픽카드에 들어 있는 영상 전용 장치가 압축을 대신합니다.
좋은 점: 보통 훨씬 빠르고, 변환하는 동안 컴퓨터가 덜 버벅입니다. H.265와 함께 켜면 효과가 큽니다.
아쉬운 점: 같은 화질이면 일반 방식보다 파일이 더 커지는 편입니다.
사용 조건: 쓸 수 있는 NVIDIA 그래픽카드가 있을 때만 켤 수 있습니다. 켤 때마다 자동으로 확인합니다.
안전장치: 그래픽카드로 변환하지 못한 영상은 자동으로 일반 방식으로 다시 변환합니다.
「빠른 변환」은 일반 방식에만 해당되어, 그래픽카드를 켜면 쓰이지 않습니다.

# 알아두세요
• 용량이 큰 고화질 원본일수록 효과가 큽니다.
• 이미 작게 압축된 영상(인터넷에서 받은 영상 등)은 어떤 옵션을 써도 별로 줄지 않습니다.
• 숫자는 짧은 시험 영상으로 잰 값이라, 영상과 컴퓨터에 따라 달라집니다.
• 실제로 얼마나 줄었는지는 변환 뒤 [자세한 결과]에서 볼 수 있습니다."""

# ---------------------------------------------------------------- 테마 색상
THEMES = {
    "glow": {  # 후광: 어두운 배경 + 은은한 블루/바이올렛
        "label": "🌙 후광 테마", "dark": True,
        "bg": "#14151f", "card": "#1c1e2c", "header": "#10111a", "field": "#232638", "head": "#2a2d42",
        "fg": "#ecebfa", "sub": "#a7abcb", "border": "#363a5e", "trough": "#262940",
        "accent": "#7b7cff", "accent2": "#b57bff", "accent_hover": "#9394ff", "on_accent": "#ffffff",
        "btn": "#2a2d45", "btn_hover": "#373b5d", "btn_dis": "#1f2133", "dis_fg": "#61658a",
        "sel": "#40427e", "row_sub": "#1f2b42", "row_single": "#232638", "err": "#ff7d93", "ok": "#7fe3b2",
        "drop": "#1d2142", "drop_fg": "#cfcfff", "glow1": "#4d6bff", "glow2": "#b86bff",
    },
    "flow": {  # 흐름: 밝은 배경 + 스카이블루/시안/라벤더
        "label": "☀️ 흐름 테마", "dark": False,
        "bg": "#eef5fc", "card": "#ffffff", "header": "#e2f0fb", "field": "#ffffff", "head": "#e6f0fa",
        "fg": "#1d2b45", "sub": "#5b6b88", "border": "#c6d9ee", "trough": "#dce8f5",
        "accent": "#2a9be8", "accent2": "#9a8cf0", "accent_hover": "#46abf1", "on_accent": "#ffffff",
        "btn": "#f5f9fe", "btn_hover": "#e2f0fc", "btn_dis": "#eef2f7", "dis_fg": "#a3b0c4",
        "sel": "#cde9fb", "row_sub": "#e6f7fb", "row_single": "#ffffff", "err": "#c62828", "ok": "#13805a",
        "drop": "#e4f3fd", "drop_fg": "#22507c", "glow1": "#34c9e0", "glow2": "#a594f9",
    },
}


def load_private_fonts(paths):
    """윈도우에 설치하지 않은 폰트 파일을 이 프로그램에서만 쓸 수 있게 불러온다."""
    ok = []
    if not ctypes or os.name != "nt":
        return ok
    for p in paths:
        try:
            if ctypes.windll.gdi32.AddFontResourceExW(ctypes.c_wchar_p(p), 0x10, 0):  # FR_PRIVATE
                ok.append(p)
        except Exception:
            pass
    return ok


_PRIVATE_LOADED = load_private_fonts(core.list_font_files())  # 프로그램 fonts 폴더 폰트


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_settings(d):
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_FILE)
        return True
    except Exception:
        return False


def parse_version(text):
    """'v1.0.2' → (1, 0, 2). 버전 모양이 아니면 None"""
    try:
        parts = tuple(int(x) for x in str(text).strip().lstrip("vV").split("."))
    except ValueError:
        return None
    return parts if len(parts) == 3 else None


def find_new_version():
    """깃허브에 더 새로운 버전이 있으면 그 이름('v1.0.3'), 없거나 확인할 수 없으면 None"""
    try:
        req = urllib.request.Request(LATEST_API, headers={"User-Agent": "VideoSubtitleMerger",
                                                          "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            tag = json.loads(r.read(1_000_000).decode("utf-8")).get("tag_name")
    except Exception:
        return None  # 인터넷이 없어도 프로그램은 그대로 쓸 수 있어야 한다
    new, cur = parse_version(tag), parse_version(APP_VERSION)
    return tag if new and cur and new > cur else None


def tk_family_for_file(root, path):
    """폰트 파일이 화면(Tk)에서 어떤 이름으로 보이는지 찾는다. 없으면 None"""
    try:
        n = core.read_font_names(path)
    except core.UserError:
        return None
    fams = set(tkfont.families(root))
    for c in [n.get("korean")] + n["families"]:
        if c and c in fams:
            return c
    return None


class App:
    def __init__(self):
        self.root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
        self.root.title(f"{APP_TITLE} v{APP_VERSION}")
        self.scale = s = max(self.root.winfo_fpixels("1i") / 96.0, 1.0)  # 화면 배율 반영
        w = min(int(1120 * s), self.root.winfo_screenwidth() - 40)
        h = min(int(900 * s), self.root.winfo_screenheight() - 80)
        self.win_size = (w, h)
        self.root.geometry(f"{w}x{h}")
        self.root.minsize(min(int(900 * s), w), min(int(640 * s), h))
        self.root.report_callback_exception = self.on_tk_error
        try:
            self.root.iconbitmap(os.path.join(RES_DIR, "icon.ico"))
        except Exception:
            pass

        self.settings = load_settings()
        self.theme_name = self.settings.get("theme") if self.settings.get("theme") in THEMES else "glow"
        self.setup_fonts()

        self.folder = tk.StringVar()   # 폴더 칸에 보이는 글자
        self.folders = []              # 작업할 폴더들
        self.job_folder = []
        self.batch_done = False        # 목록의 작업을 끝까지 마쳤는지
        self.preset = tk.StringVar(value=self.settings.get("preset") if self.settings.get("preset") in core.PRESETS else "balanced")
        self.codec = tk.StringVar(value=self.settings.get("codec") if self.settings.get("codec") in core.CODECS else core.DEFAULT_CODEC)
        self.fast = tk.BooleanVar(value=bool(self.settings.get("fast", False)))
        self.gpu = tk.BooleanVar(value=bool(self.settings.get("gpu", False)))
        self.gpu_ok = None   # 그래픽카드 확인 결과 (None이면 확인 중)
        self.sub_mode = tk.StringVar(value=self.settings.get("sub_mode") if self.settings.get("sub_mode") in core.SUB_MODES else "hard")
        self.skip_existing = tk.BooleanVar(value=bool(self.settings.get("skip_existing", True)))
        self.theme_var = tk.StringVar(value=self.theme_name)
        self.sub_font_var = tk.StringVar()
        self.sub_font_choices = []   # [(표시 이름, 경로)]  경로 ""는 맑은 고딕
        self.sub_font_path = ""
        self.font_check = None
        self.jobs = []
        self.statuses = {}
        self.q = queue.Queue()
        self.worker = None
        self.cancel_event = threading.Event()
        self.estimator = None
        self.file_start = None
        self.cur_index = None
        self.cur_fraction = 0.0
        self.tick_job = None
        self.titlebar_ok = None
        self.ffmpeg = core.find_tool("ffmpeg")
        self.ffprobe = core.find_tool("ffprobe")

        self.style = ttk.Style(self.root)
        self.style.theme_use("clam")
        self.build_ui()
        self.init_sub_fonts()
        self.apply_theme(self.theme_name, animate=False)
        self.fit_window()
        self.root.bind("<Configure>", self.on_resize, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_job = self.root.after(100, self.poll_queue)
        self.root.bind("<Destroy>", self.on_destroy, add="+")
        self.root.after(60, lambda: self.set_titlebar(THEMES[self.theme_name]))
        if self.ui_font_note:
            self.log(self.ui_font_note, "error")
        threading.Thread(target=lambda: self.q.put(("gpucheck", {"result": core.check_gpu(self.ffmpeg)})), daemon=True).start()
        threading.Thread(target=lambda: self.q.put(("newversion", {"tag": find_new_version()})), daemon=True).start()
        if not (self.ffmpeg and self.ffprobe):
            self.log("FFmpeg(영상 변환 도구)를 찾을 수 없습니다. 설치 후 다시 실행해 주세요.", "error")
            messagebox.showerror(APP_TITLE, "FFmpeg(영상 변환 도구)를 찾을 수 없습니다.\n\n"
                                 "FFmpeg를 설치한 뒤 프로그램을 다시 켜 주세요.")

    # ------------------------------------------------------------ 폰트
    def setup_fonts(self):
        fams = set(tkfont.families(self.root))
        family, self.ui_font_note = None, ""
        p = core.find_default_font_file()
        cands = []
        if p:
            try:
                n = core.read_font_names(p)
                cands += [n.get("korean")] + n["families"]
            except core.UserError:
                pass
        cands += ["학교안심 그림일기 OTF R", core.DEFAULT_FONT_FAMILY]
        for c in cands:
            if c and c in fams:
                family = c
                break
        if not family:
            family = FALLBACK_UI_FONT
            self.ui_font_note = ("화면 폰트 '학교안심 그림일기 OTF R'을 찾지 못해 맑은 고딕으로 표시합니다. "
                                 f"폰트 파일(.otf/.ttf)을 '{core.FONTS_DIR}' 폴더에 넣고 프로그램을 다시 켜 주세요.")
        self.ui_family = family
        hand = family != FALLBACK_UI_FONT  # 손글씨체는 같은 크기에서 작아 보여 조금 키움
        b = 12 if hand else 10
        self.f_base = tkfont.Font(self.root, family=family, size=b)
        self.f_small = tkfont.Font(self.root, family=family, size=b - 1)
        self.f_label = tkfont.Font(self.root, family=family, size=b + 1)
        self.f_big = tkfont.Font(self.root, family=family, size=b + 3)
        self.f_title = tkfont.Font(self.root, family=family, size=b + 9)
        self.f_time = tkfont.Font(self.root, family=family, size=b + 1)
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont", "TkTooltipFont",
                     "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont"):
            try:
                tkfont.nametofont(name).configure(family=family, size=b)
            except tk.TclError:
                pass
        self.root.option_add("*TCombobox*Listbox.font", self.f_base)
        self.row_h = self.f_base.metrics("linespace") + int(12 * self.scale)

    # ------------------------------------------------------------ 화면 구성
    def build_ui(self):
        pad = {"padx": 12, "pady": 5}
        # 0. 머리글 (제목 + 테마 선택)
        self.header = tk.Frame(self.root, bd=0, highlightthickness=0)
        self.header.pack(side="top", fill="x")
        hin = tk.Frame(self.header, bd=0, highlightthickness=0)
        hin.pack(fill="x", padx=16, pady=(10, 8))
        self.header_inner = hin
        self.title_lbl = tk.Label(hin, text="🎬 " + APP_TITLE, font=self.f_title, bd=0)
        self.title_lbl.pack(side="left")
        self.subtitle_lbl = tk.Label(hin, text="  영상 + 자막 합치기 · 원본은 그대로 보존", font=self.f_small, bd=0)
        self.subtitle_lbl.pack(side="left", pady=(8, 0))
        tsw = tk.Frame(hin, bd=0, highlightthickness=0)
        tsw.pack(side="right")
        self.theme_frame = tsw
        self.btn_update = ttk.Button(tsw, text="", command=lambda: webbrowser.open(RELEASES_URL))  # 새 버전이 있을 때만 보임
        self.theme_caption = tk.Label(tsw, text="화면 테마 ", font=self.f_small, bd=0)
        self.theme_caption.pack(side="left")
        self.theme_buttons = {}
        for key in ("glow", "flow"):
            b = ttk.Radiobutton(tsw, text=THEMES[key]["label"], value=key, variable=self.theme_var,
                                style="Seg.Toolbutton", command=lambda k=key: self.on_theme(k))
            b.pack(side="left", padx=(4, 0))
            self.theme_buttons[key] = b
        self.glow_bar = tk.Canvas(self.root, height=max(3, int(4 * self.scale)), bd=0, highlightthickness=0)
        self.glow_bar.pack(side="top", fill="x")
        self.glow_bar.bind("<Configure>", lambda e: self.draw_glow())

        # 1. 폴더 선택
        f1 = ttk.LabelFrame(self.root, text=" ① 영상이 들어 있는 폴더 ", style="Card.TLabelframe")
        f1.pack(side="top", fill="x", **pad)
        self.f1, self.pad = f1, pad
        row = ttk.Frame(f1, style="Card.TFrame")
        row.pack(fill="x", padx=10, pady=(8, 6))
        self.folder_entry = ttk.Entry(row, textvariable=self.folder, state="readonly", font=self.f_base)
        self.folder_entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.btn_pick = ttk.Button(row, text="📁 폴더 추가", command=self.pick_folder)
        self.btn_pick.pack(side="left", padx=(8, 0))
        self.btn_remove = ttk.Button(row, text="➖ 폴더 빼기", command=self.on_remove)
        self.btn_remove.pack(side="left", padx=(8, 0))
        self.btn_rescan = ttk.Button(row, text="🔄 다시 찾기", command=self.rescan)
        self.btn_rescan.pack(side="left", padx=(8, 0))
        drop_text = ("여기에 폴더를 끌어다 놓아도 됩니다 (여러 개도 한 번에)" if HAS_DND
                     else "[폴더 추가] 버튼을 눌러 폴더를 고르세요")
        self.drop = tk.Label(f1, text="📂  " + drop_text, relief="flat", bd=0, font=self.f_base,
                             pady=int(8 * self.scale), highlightthickness=1)
        self.drop.pack(fill="x", padx=10, pady=(0, 10))
        if HAS_DND:
            for w in (self.drop, self.root):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self.on_drop)

        # 2. 찾은 영상 목록
        f2 = ttk.LabelFrame(self.root, text=" ② 찾은 영상 목록 ", style="Card.TLabelframe")
        cols = ("kind", "file", "sub", "status")
        self.tree = ttk.Treeview(f2, columns=cols, show="headings", height=6)
        for c, t, w, st in (("kind", "작업 종류", 140, False), ("file", "영상 파일", 380, True),
                            ("sub", "짝이 된 자막", 220, True), ("status", "상태", 190, True)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=int(w * self.scale), stretch=st, anchor="w")
        sb = ttk.Scrollbar(f2, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=10, padx=(0, 10))  # 창이 좁아도 스크롤 막대가 잘리지 않게 먼저 배치
        self.tree.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        self.count_row = ttk.Frame(self.root)
        self.btn_log = ttk.Button(self.count_row, text="📝 작업 기록 보기", command=self.toggle_log)
        self.btn_help = ttk.Button(self.count_row, text="❓ 옵션 설명", command=self.show_help)
        self.btn_report = ttk.Button(self.count_row, text="📊 자세한 결과", command=self.show_report)
        self.reports = {}         # 영상 번호 → 자세한 결과
        self.report_win = None
        self.count_label = ttk.Label(self.count_row, text="폴더를 추가하면 영상을 자동으로 찾아 보여줍니다.",
                                     style="Sub.TLabel")

        # 3. 설정
        f3 = ttk.LabelFrame(self.root, text=" ③ 설정 ", style="Card.TLabelframe")
        self.opt_widgets = []
        r1 = ttk.Frame(f3, style="Card.TFrame")
        r1.pack(fill="x", padx=10, pady=(8, 3))
        ttk.Label(r1, text="압축 강도", style="CardBold.TLabel", width=9).pack(side="left")
        for key in ("high", "balanced", "small", "copy"):
            label = core.PRESETS[key]["label"] + (" (추천)" if key == "balanced" else "")
            rb = ttk.Radiobutton(r1, text=label, value=key, variable=self.preset, style="Card.TRadiobutton",
                                 command=self.on_preset)
            rb.pack(side="left", padx=(4, 14))
            self.opt_widgets.append(rb)
        r2 = ttk.Frame(f3, style="Card.TFrame")
        r2.pack(fill="x", padx=10, pady=3)
        ttk.Label(r2, text="자막 방식", style="CardBold.TLabel", width=9).pack(side="left")
        self.sub_radios = []
        for key in ("hard", "soft"):
            label = core.SUB_MODES[key] + (" (추천)" if key == "hard" else "")
            rb = ttk.Radiobutton(r2, text=label, value=key, variable=self.sub_mode, style="Card.TRadiobutton",
                                 command=self.on_sub_mode)
            rb.pack(side="left", padx=(4, 14))
            self.sub_radios.append(rb)
            self.opt_widgets.append(rb)
        r4 = ttk.Frame(f3, style="Card.TFrame")
        r4.pack(fill="x", padx=10, pady=3)
        ttk.Label(r4, text="자막 폰트", style="CardBold.TLabel", width=9).pack(side="left")
        self.font_combo = ttk.Combobox(r4, textvariable=self.sub_font_var, state="readonly",
                                       font=self.f_base, width=38)
        self.font_combo.pack(side="left", padx=(4, 6), ipady=2)
        self.font_combo.bind("<<ComboboxSelected>>", lambda e: self.on_font_selected())
        self.btn_font_file = ttk.Button(r4, text="🔤 폰트 파일 선택", command=self.pick_font_file)
        self.btn_font_file.pack(side="left", padx=(0, 6))
        self.btn_font_dir = ttk.Button(r4, text="fonts 폴더 열기", command=self.open_fonts_dir)
        self.btn_font_dir.pack(side="left")
        self.opt_widgets += [self.font_combo, self.btn_font_file]
        r5 = self.font_row = ttk.Frame(f3, style="Card.TFrame")
        r5.pack(fill="x", padx=10, pady=(0, 3))
        ttk.Label(r5, text="", style="Card.TLabel", width=9).pack(side="left")
        self.font_preview = ttk.Label(r5, text="", style="Card.TLabel")
        self.font_preview.pack(side="left", padx=(4, 12))
        self.font_status = ttk.Label(r5, text="", style="CardSub.TLabel")
        self.font_status.pack(side="left")
        r3 = self.extra_row = ttk.Frame(f3, style="Card.TFrame")
        r3.pack(fill="x", padx=10, pady=(3, 10))
        ttk.Label(r3, text="추가 옵션", style="CardBold.TLabel", width=9).pack(side="left")
        self.cb_fast = ttk.Checkbutton(r3, text="빠른 변환 (조금 커짐)", variable=self.fast,
                                       style="Card.TCheckbutton", command=self.save_now)
        self.cb_codec = ttk.Checkbutton(r3, text="H.265로 용량 더 줄이기", variable=self.codec,
                                        onvalue="h265", offvalue=core.DEFAULT_CODEC, style="Card.TCheckbutton",
                                        command=self.on_codec)
        self.cb_skip = ttk.Checkbutton(r3, text="만든 결과물 건너뛰기", variable=self.skip_existing,
                                       style="Card.TCheckbutton", command=self.save_now)
        self.cb_gpu = ttk.Checkbutton(r3, text="그래픽카드로 변환", variable=self.gpu, state="disabled",
                                      style="Card.TCheckbutton", command=self.on_gpu)
        for cb in (self.cb_fast, self.cb_codec, self.cb_gpu, self.cb_skip):
            cb.pack(side="left", padx=(4, 10))
            self.opt_widgets.append(cb)

        # 4. 실행 / 진행률
        f4 = ttk.LabelFrame(self.root, text=" ④ 실행 ", style="Card.TLabelframe")
        btns = self.btn_box = ttk.Frame(f4, style="Card.TFrame")
        btns.pack(side="left", fill="y", padx=10, pady=10)
        self.btn_start = ttk.Button(btns, text="▶  시작", style="Accent.TButton", command=self.start)
        self.btn_start.grid(row=0, column=0, sticky="ew")
        self.btn_cancel = ttk.Button(btns, text="■  취소", style="Big.TButton", command=self.cancel,
                                     state="disabled")
        self.btn_cancel.grid(row=1, column=0, sticky="ew", pady=(6, 6))
        self.btn_open = ttk.Button(btns, text="📂 결과 폴더 열기", command=self.open_result)
        self.btn_open.grid(row=2, column=0, sticky="ew")
        pf = ttk.Frame(f4, style="Card.TFrame")
        pf.pack(side="left", fill="both", expand=True, padx=(8, 12), pady=10)
        l1 = ttk.Frame(pf, style="Card.TFrame")
        l1.pack(fill="x")
        self.overall_label = ttk.Label(l1, text="전체 진행률 0%", style="CardBold.TLabel")
        self.overall_label.pack(side="left")
        self.queue_label = ttk.Label(l1, text="", style="CardSub.TLabel")
        self.queue_label.pack(side="right")
        self.progress = ttk.Progressbar(pf, maximum=100, style="Main.Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(4, 6))
        tl = ttk.Frame(pf, style="Card.TFrame")
        tl.pack(fill="x")
        self.time_elapsed = ttk.Label(tl, text="⏱ 경과 00:00", style="Time.TLabel")
        self.time_elapsed.pack(side="left")
        self.time_left = ttk.Label(tl, text="⏳ 남은 시간 -", style="Time.TLabel")
        self.time_left.pack(side="left", padx=(22, 0))
        self.time_done = ttk.Label(tl, text="🏁 완료 예정 -", style="TimeAccent.TLabel")
        self.time_done.pack(side="left", padx=(22, 0))
        sep = self.progress_sep = ttk.Separator(pf)
        sep.pack(fill="x", pady=(8, 6))
        self.current_label = ttk.Label(pf, text="현재 작업: -", style="Card.TLabel")
        self.current_label.pack(anchor="w")
        fl = self.file_row = ttk.Frame(pf, style="Card.TFrame")
        fl.pack(fill="x", pady=(3, 0))
        self.file_progress = ttk.Progressbar(fl, maximum=100, style="File.Horizontal.TProgressbar")
        self.file_progress.pack(side="left", fill="x", expand=True)
        self.file_time = ttk.Label(fl, text="", style="CardSub.TLabel", width=24, anchor="e")
        self.file_time.pack(side="left", padx=(10, 0))

        # 5. 작업 기록
        f5 = ttk.LabelFrame(self.root, text=" 작업 기록 ", style="Card.TLabelframe")
        self.logbox = tk.Text(f5, height=4, wrap="word", font=self.f_small, state="disabled",
                              bd=0, highlightthickness=0, padx=8, pady=6)
        lsb = ttk.Scrollbar(f5, orient="vertical", command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=lsb.set)
        self.logbox.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        lsb.pack(side="left", fill="y", pady=10, padx=(0, 10))

        self.f2, self.f3, self.f4, self.f5 = f2, f3, f4, f5
        self.count_label.pack(side="left")
        self.btn_help.pack(side="right")
        self.btn_report.pack(side="right", padx=(0, 6))
        self.compact = False      # 작은 화면용 배치인지
        self.log_shown = False    # 작은 화면에서 목록 대신 작업 기록을 보고 있는지
        self.full_height = None
        self.place_panels()

    def place_panels(self):
        """아래쪽 칸부터 자리를 잡고, 남는 공간을 영상 목록이 차지 (창이 작아도 버튼이 잘리지 않음)"""
        for w in (self.f2, self.f3, self.f4, self.f5, self.count_row):
            w.pack_forget()
        if not self.compact:
            self.f5.pack(side="bottom", fill="x", **self.pad)
        self.f4.pack(side="bottom", fill="x", **self.pad)
        self.f3.pack(side="bottom", fill="x", **self.pad)
        self.count_row.pack(side="bottom", fill="x", padx=16)
        # 작은 화면에서는 목록과 작업 기록이 같은 자리를 번갈아 쓴다
        main = self.f5 if self.compact and self.log_shown else self.f2
        main.pack(side="top", fill="both", expand=True, **self.pad)

    def set_compact(self, compact):
        """창이 낮으면 꼭 필요하지 않은 부분을 접어서 영상 목록이 보이게 한다."""
        self.compact, self.log_shown = compact, False
        if compact:
            for w in (self.drop, self.font_row, self.progress_sep, self.file_row):
                w.pack_forget()
            self.btn_cancel.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=0)
            self.btn_open.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
            self.btn_log.configure(text="📝 작업 기록 보기")
            self.btn_log.pack(side="right", padx=(0, 6))
        else:
            self.drop.pack(fill="x", padx=10, pady=(0, 10))
            self.font_row.pack(fill="x", padx=10, pady=(0, 3), before=self.extra_row)
            self.progress_sep.pack(fill="x", pady=(8, 6), before=self.current_label)
            self.file_row.pack(fill="x", pady=(3, 0))
            self.btn_cancel.grid(row=1, column=0, sticky="ew", padx=0, pady=(6, 6))
            self.btn_open.grid(row=2, column=0, columnspan=1, sticky="ew", pady=0)
            self.btn_log.pack_forget()
        self.place_panels()

    def toggle_log(self):
        self.log_shown = not self.log_shown
        self.btn_log.configure(text="🎞 영상 목록 보기" if self.log_shown else "📝 작업 기록 보기")
        self.place_panels()
        self.logbox.see("end")

    def fit_window(self):
        """다 펼쳤을 때 필요한 높이를 재서, 화면이 허락하면 처음부터 그 높이로 연다."""
        self.root.update_idletasks()
        parts = (self.header, self.glow_bar, self.f1, self.f3, self.f4, self.f5, self.count_row)
        lst = self.f2.winfo_reqheight() - self.tree.winfo_reqheight() + 3 * self.row_h  # 제목 줄 + 영상 2줄
        self.full_height = sum(w.winfo_reqheight() for w in parts) + lst + 5 * 2 * self.pad["pady"]
        w, h = self.win_size
        h = min(max(h, self.full_height + self.row_h), self.root.winfo_screenheight() - 80)
        self.root.geometry(f"{w}x{h}")
        self.set_compact(h < self.full_height)

    def on_resize(self, event):
        if event.widget is self.root and self.full_height:
            compact = event.height < self.full_height
            if compact != self.compact:
                self.set_compact(compact)

    # ------------------------------------------------------------ 테마
    def style_all(self, P):
        st = self.style
        s = self.scale
        st.configure(".", background=P["bg"], foreground=P["fg"], fieldbackground=P["field"],
                     bordercolor=P["border"], lightcolor=P["bg"], darkcolor=P["bg"], troughcolor=P["trough"],
                     focuscolor=P["accent"], selectbackground=P["sel"], selectforeground=P["fg"],
                     insertcolor=P["fg"], arrowcolor=P["fg"], font=self.f_base)
        st.configure("TFrame", background=P["bg"])
        st.configure("Card.TFrame", background=P["card"])
        st.configure("TLabel", background=P["bg"], foreground=P["fg"], font=self.f_base)
        st.configure("Sub.TLabel", background=P["bg"], foreground=P["sub"], font=self.f_small)
        st.configure("Card.TLabel", background=P["card"], foreground=P["fg"], font=self.f_base)
        st.configure("CardBold.TLabel", background=P["card"], foreground=P["fg"], font=self.f_label)
        st.configure("CardSub.TLabel", background=P["card"], foreground=P["sub"], font=self.f_small)
        st.configure("Time.TLabel", background=P["card"], foreground=P["fg"], font=self.f_time)
        st.configure("TimeAccent.TLabel", background=P["card"], foreground=P["accent"], font=self.f_time)
        st.configure("Card.TLabelframe", background=P["card"], bordercolor=P["border"],
                     lightcolor=P["card"], darkcolor=P["card"], relief="solid", borderwidth=1)
        st.configure("Card.TLabelframe.Label", background=P["bg"], foreground=P["accent"], font=self.f_label)
        bpad = (int(14 * s), int(7 * s))
        st.configure("TButton", background=P["btn"], foreground=P["fg"], bordercolor=P["border"],
                     lightcolor=P["btn"], darkcolor=P["btn"], padding=bpad, font=self.f_base, focuscolor=P["btn"])
        st.map("TButton", background=[("disabled", P["btn_dis"]), ("pressed", P["sel"]), ("active", P["btn_hover"])],
               foreground=[("disabled", P["dis_fg"])],
               lightcolor=[("active", P["btn_hover"])], darkcolor=[("active", P["btn_hover"])],
               bordercolor=[("active", P["accent"])])
        big = (int(18 * s), int(9 * s))
        st.configure("Big.TButton", background=P["btn"], foreground=P["fg"], padding=big, font=self.f_big,
                     lightcolor=P["btn"], darkcolor=P["btn"], bordercolor=P["border"], focuscolor=P["btn"])
        st.map("Big.TButton", background=[("disabled", P["btn_dis"]), ("active", P["btn_hover"])],
               foreground=[("disabled", P["dis_fg"])], bordercolor=[("active", P["err"])])
        st.configure("Accent.TButton", background=P["accent"], foreground=P["on_accent"], padding=big,
                     font=self.f_big, lightcolor=P["accent"], darkcolor=P["accent"], bordercolor=P["accent"],
                     focuscolor=P["accent"])
        st.map("Accent.TButton", background=[("disabled", P["btn_dis"]), ("pressed", P["accent2"]),
                                             ("active", P["accent_hover"])],
               foreground=[("disabled", P["dis_fg"])],
               lightcolor=[("active", P["accent_hover"])], darkcolor=[("active", P["accent_hover"])],
               bordercolor=[("disabled", P["border"]), ("active", P["accent2"])])
        st.configure("Seg.Toolbutton", background=P["btn"], foreground=P["fg"], padding=(int(12 * s), int(5 * s)),
                     font=self.f_small, bordercolor=P["border"], lightcolor=P["btn"], darkcolor=P["btn"],
                     relief="flat", focuscolor=P["btn"])
        st.map("Seg.Toolbutton", background=[("selected", P["accent"]), ("active", P["btn_hover"])],
               foreground=[("selected", P["on_accent"])],
               lightcolor=[("selected", P["accent"])], darkcolor=[("selected", P["accent"])],
               bordercolor=[("selected", P["accent2"])])
        for name in ("Card.TRadiobutton", "Card.TCheckbutton"):
            st.configure(name, background=P["card"], foreground=P["fg"], font=self.f_base,
                         indicatorbackground=P["field"], indicatorforeground=P["on_accent"],
                         indicatormargin=(0, 0, int(6 * s), 0), focuscolor=P["card"],
                         upperbordercolor=P["border"], lowerbordercolor=P["border"])
            st.map(name, background=[("active", P["card"])],
                   foreground=[("disabled", P["dis_fg"]), ("active", P["accent"])],
                   indicatorbackground=[("disabled", P["btn_dis"]), ("selected", P["accent"]),
                                        ("pressed", P["sel"])])
        st.configure("TEntry", fieldbackground=P["field"], foreground=P["fg"], bordercolor=P["border"],
                     lightcolor=P["field"], darkcolor=P["field"], padding=4)
        st.map("TEntry", fieldbackground=[("readonly", P["field"])], foreground=[("readonly", P["fg"])],
               bordercolor=[("focus", P["accent"])])
        st.configure("TCombobox", fieldbackground=P["field"], background=P["btn"], foreground=P["fg"],
                     arrowcolor=P["fg"], bordercolor=P["border"], lightcolor=P["field"], darkcolor=P["field"],
                     selectbackground=P["field"], selectforeground=P["fg"], padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", P["field"]), ("disabled", P["btn_dis"])],
               foreground=[("disabled", P["dis_fg"]), ("readonly", P["fg"])],
               selectbackground=[("readonly", P["field"])], selectforeground=[("readonly", P["fg"])],
               background=[("active", P["btn_hover"])], bordercolor=[("focus", P["accent"])])
        st.configure("Treeview", background=P["field"], fieldbackground=P["field"], foreground=P["fg"],
                     rowheight=self.row_h, font=self.f_base, bordercolor=P["border"],
                     lightcolor=P["field"], darkcolor=P["field"])
        st.map("Treeview", background=[("selected", P["sel"])], foreground=[("selected", P["fg"])])
        st.configure("Treeview.Heading", background=P["head"], foreground=P["fg"], font=self.f_label,
                     bordercolor=P["border"], lightcolor=P["head"], darkcolor=P["head"],
                     padding=(6, int(5 * s)), relief="flat")
        st.map("Treeview.Heading", background=[("active", P["btn_hover"])])
        st.configure("Vertical.TScrollbar", background=P["btn"], troughcolor=P["trough"], arrowcolor=P["sub"],
                     bordercolor=P["trough"], lightcolor=P["btn"], darkcolor=P["btn"])
        st.map("Vertical.TScrollbar", background=[("active", P["btn_hover"])])
        st.configure("Main.Horizontal.TProgressbar", background=P["accent"], troughcolor=P["trough"],
                     bordercolor=P["trough"], lightcolor=P["accent2"], darkcolor=P["accent"],
                     thickness=int(16 * s))
        st.configure("File.Horizontal.TProgressbar", background=P["accent2"], troughcolor=P["trough"],
                     bordercolor=P["trough"], lightcolor=P["accent2"], darkcolor=P["accent2"],
                     thickness=int(8 * s))
        st.configure("TSeparator", background=P["border"])

    def apply_theme(self, name, animate=True):
        if name not in THEMES:
            name = "glow"
        self.theme_name = name
        self.theme_var.set(name)
        P = self.P = THEMES[name]

        def paint():
            self.style_all(P)
            self.root.configure(bg=P["bg"])
            for w in (self.header, self.header_inner, self.theme_frame):
                w.configure(bg=P["header"])
            self.title_lbl.configure(bg=P["header"], fg=P["fg"])
            self.subtitle_lbl.configure(bg=P["header"], fg=P["sub"])
            self.theme_caption.configure(bg=P["header"], fg=P["sub"])
            self.drop.configure(bg=P["drop"], fg=P["drop_fg"], highlightbackground=P["border"],
                                highlightcolor=P["accent"])
            self.logbox.configure(bg=P["field"], fg=P["fg"], insertbackground=P["fg"],
                                  selectbackground=P["sel"], selectforeground=P["fg"])
            self.logbox.tag_configure("error", foreground=P["err"])
            self.logbox.tag_configure("ok", foreground=P["ok"])
            self.tree.tag_configure("sub", background=P["row_sub"], foreground=P["fg"])
            self.tree.tag_configure("single", background=P["row_single"], foreground=P["fg"])
            self.tree.tag_configure("error", background=P["row_single"], foreground=P["err"])
            self.restyle_combo_popdown(P)
            self.draw_glow()
            self.set_titlebar(P)

        if animate:
            self.fade(paint)
        else:
            paint()

    def fade(self, middle):
        """화면이 살짝 어두워졌다 밝아지며 테마가 부드럽게 바뀜"""
        steps_out = [0.94, 0.86, 0.78]
        steps_in = [0.86, 0.94, 1.0]

        def go(seq, i, after):
            if i < len(seq):
                try:
                    self.root.attributes("-alpha", seq[i])
                except tk.TclError:
                    pass
                self.root.after(22, lambda: go(seq, i + 1, after))
            else:
                after()

        def mid():
            middle()
            self.root.update_idletasks()
            go(steps_in, 0, lambda: None)
        go(steps_out, 0, mid)

    def restyle_combo_popdown(self, P):
        opts = {"background": P["field"], "foreground": P["fg"], "selectBackground": P["accent"],
                "selectForeground": P["on_accent"]}
        for k, v in opts.items():
            self.root.option_add(f"*TCombobox*Listbox.{k}", v)
        try:
            pd = self.root.tk.call("ttk::combobox::PopdownWindow", self.font_combo)
            self.root.tk.call(f"{pd}.f.l", "configure", "-background", P["field"], "-foreground", P["fg"],
                              "-selectbackground", P["accent"], "-selectforeground", P["on_accent"],
                              "-font", self.f_base)
        except tk.TclError:
            pass

    def draw_glow(self):
        c = self.glow_bar
        P = getattr(self, "P", THEMES["glow"])
        c.configure(bg=P["header"])
        c.delete("all")
        w = max(c.winfo_width(), 2)
        h = max(c.winfo_height(), 2)
        stops = [P["glow1"], P["accent"], P["glow2"]]

        def rgb(x):
            return [int(x[i:i + 2], 16) for i in (1, 3, 5)]
        n = 120
        for k in range(n):
            t = k / (n - 1)
            seg = min(int(t * 2), 1)
            lt = t * 2 - seg
            a, b = rgb(stops[seg]), rgb(stops[seg + 1])
            col = "#%02x%02x%02x" % tuple(int(a[j] + (b[j] - a[j]) * lt) for j in range(3))
            x0 = int(w * k / n)
            x1 = int(w * (k + 1) / n) + 1
            c.create_rectangle(x0, 0, x1, h, fill=col, outline="")

    def set_titlebar(self, P):
        """윈도우 11 제목 표시줄을 테마에 맞게 (후광=어둡게, 흐름=밝게)"""
        if not ctypes or os.name != "nt":
            return
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            dwm = ctypes.windll.dwmapi

            def setattr_(attr, val):
                v = ctypes.c_int(val)
                return dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

            def colorref(hexs):
                r, g, b = int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16)
                return r | (g << 8) | (b << 16)
            r1 = setattr_(20, 1 if P["dark"] else 0)          # 다크 모드 제목 표시줄
            if r1 != 0:
                setattr_(19, 1 if P["dark"] else 0)           # 구버전 윈도우 10
            r2 = setattr_(35, colorref(P["header"]))          # 제목 표시줄 색 (윈도우 11)
            r3 = setattr_(36, colorref(P["fg"]))              # 제목 글자 색 (윈도우 11)
            self.titlebar_ok = (r1 == 0, r2 == 0, r3 == 0)
        except Exception as e:
            self.titlebar_ok = (False, False, False)
            self.log(f"제목 표시줄 색을 바꾸지 못했습니다(화면 사용에는 문제 없음): {e}")

    def on_theme(self, key):
        if key != self.theme_name:
            self.apply_theme(key, animate=True)
            self.save_now()
            self.log(f"화면 테마를 '{THEMES[key]['label'].split(' ', 1)[1]}'로 바꿨습니다.")

    # ------------------------------------------------------------ 자막 폰트
    def init_sub_fonts(self):
        saved = self.settings.get("sub_font", None)
        self.refresh_font_choices(extra=saved if saved else None)
        if saved is None:  # 처음 실행: 학교안심 그림일기를 기본으로
            d = core.find_default_font_file()
            self.select_sub_font(d or "", check=True, save=False)
        elif saved and not os.path.isfile(saved):
            self.log("저장된 자막 폰트 파일을 찾을 수 없어 기본 폰트로 바꿨습니다.", "error")
            d = core.find_default_font_file()
            self.select_sub_font(d or "", check=True, save=True)
        else:
            self.select_sub_font(saved, check=True, save=False)
        self.on_sub_mode(save=False)

    def refresh_font_choices(self, extra=None):
        choices = [(SYSTEM_SUB_FONT_LABEL, "")]
        seen = set()
        paths = core.list_font_files()
        d = core.find_default_font_file()
        if d:
            paths.append(d)
        if extra:
            paths.append(extra)
        for p in paths:
            key = os.path.normcase(os.path.abspath(p))
            if key in seen or not os.path.isfile(p):
                continue
            seen.add(key)
            where = "fonts 폴더" if os.path.normcase(os.path.dirname(key)) == os.path.normcase(core.FONTS_DIR) else "직접 선택"
            try:
                n = core.read_font_names(p)
                short = n.get("korean") or n["family"]  # 한글 이름이 있으면 짧게 한글 이름만
            except core.UserError:
                short = os.path.basename(p)
            choices.append((f"{short}  [{where}]", p))
        self.sub_font_choices = choices
        self.font_combo.configure(values=[c[0] for c in choices])

    def select_sub_font(self, path, check=True, save=True):
        if path and not any(os.path.normcase(p) == os.path.normcase(path) for _, p in self.sub_font_choices):
            self.refresh_font_choices(extra=path)
        for label, p in self.sub_font_choices:
            if os.path.normcase(p) == os.path.normcase(path or ""):
                self.sub_font_var.set(label)
                break
        self.sub_font_path = path or ""
        self.font_check = None
        self.update_font_preview()
        if save:
            self.save_now()
        if check:
            self.run_font_check()

    def on_font_selected(self):
        label = self.sub_font_var.get()
        for l, p in self.sub_font_choices:
            if l == label:
                self.select_sub_font(p)
                return

    def pick_font_file(self):
        p = filedialog.askopenfilename(title="자막에 쓸 폰트 파일을 고르세요",
                                       filetypes=[("폰트 파일", "*.otf *.ttf"), ("모든 파일", "*.*")])
        if not p:
            return
        p = os.path.normpath(p)
        try:
            core.font_family_for_ffmpeg(p)
        except core.UserError as e:
            messagebox.showwarning(APP_TITLE, str(e))
            return
        load_private_fonts([p])
        self.select_sub_font(p)
        self.log(f"자막 폰트 선택: {core.font_label(p)}")

    def open_fonts_dir(self):
        try:
            os.makedirs(core.FONTS_DIR, exist_ok=True)
            os.startfile(core.FONTS_DIR)
        except OSError as e:
            messagebox.showwarning(APP_TITLE, f"fonts 폴더를 열 수 없습니다: {e}")

    def update_font_preview(self):
        sample = "가나다 자막 미리보기 Aa 123"
        if not self.sub_font_path:
            self.font_preview.configure(text=sample, font=tkfont.Font(self.root, family="Malgun Gothic",
                                                                      size=self.f_base.cget("size")))
            return
        fam = tk_family_for_file(self.root, self.sub_font_path)
        if not fam:
            load_private_fonts([self.sub_font_path])
            fam = tk_family_for_file(self.root, self.sub_font_path)
        if fam:
            self.font_preview.configure(text=sample, font=tkfont.Font(self.root, family=fam,
                                                                      size=self.f_base.cget("size") + 1))
        else:
            self.font_preview.configure(text="(미리보기를 표시할 수 없는 폰트)", font=self.f_small)

    def run_font_check(self):
        path = self.sub_font_path
        if not path:
            self.font_status.configure(text="✔ 윈도우 기본 글꼴 사용")
            self.font_check = {"ok": True}
            return
        if not self.ffmpeg:
            self.font_status.configure(text="")
            return
        self.font_status.configure(text="⏳ FFmpeg로 폰트 확인 중…")

        def work():
            try:
                r = core.check_sub_font(path, self.ffmpeg)
            except core.UserError as e:
                r = {"ok": False, "error": str(e)}
            except Exception as e:
                r = {"ok": False, "error": f"폰트 확인 중 문제: {e}"}
            self.q.put(("fontcheck", {"path": path, "result": r}))
        threading.Thread(target=work, daemon=True).start()

    def show_font_check(self, path, r):
        if path != self.sub_font_path:
            return
        self.font_check = r
        if r.get("error"):
            self.font_status.configure(text="⚠ " + r["error"])
            self.log(f"자막 폰트 확인 실패: {r['error']}", "error")
        elif r["ok"] and not r["missing_glyphs"]:
            self.font_status.configure(text=f"✔ FFmpeg 확인 완료 – '{r['family']}'로 자막이 입혀집니다")
        elif r["ok"]:
            self.font_status.configure(text="⚠ 이 폰트에 없는 글자는 맑은 고딕으로 채워집니다")
        else:
            self.font_status.configure(text=f"⚠ FFmpeg가 이 폰트를 쓰지 못하고 '{r.get('used')}'로 대체합니다")
            self.log(f"자막 폰트 경고: 지정한 폰트 대신 '{r.get('used')}'가 사용됩니다.", "error")

    def on_preset(self):
        if self.preset.get() == "copy":
            self.log("'압축 안 함'은 화질·소리를 그대로 두고 자막만 넣습니다. 몇 초면 끝나지만 용량은 줄지 않고, "
                     "자막은 켜고 끌 수 있는 방식(.mkv)으로 들어갑니다.")
        for iid in self.tree.get_children():
            self.tree.set(iid, "kind", self.jobs[int(iid)].label_for(self.preset.get()))
        self.on_sub_mode()

    def on_sub_mode(self, save=True):
        copy = self.preset.get() == "copy"  # 자막만 넣을 때는 소프트서브만 가능
        hard = self.sub_mode.get() == "hard" and not copy
        if not self.is_running():
            for w in self.sub_radios + [self.cb_codec]:
                w.configure(state="disabled" if copy else "normal")
            self.cb_gpu.configure(state="normal" if self.gpu_ready() and not copy else "disabled")
            self.cb_fast.configure(state="disabled" if copy or self.use_gpu() else "normal")
            st = "readonly" if hard else "disabled"
            self.font_combo.configure(state=st)
            self.btn_font_file.configure(state="normal" if hard else "disabled")
        if not hard:
            self.font_status.configure(text="(소프트서브는 재생 프로그램의 글꼴로 표시됩니다)")
        elif self.font_check is not None:
            r = self.font_check
            if self.sub_font_path and "family" in r:
                self.show_font_check(self.sub_font_path, r)
            elif not self.sub_font_path:
                self.font_status.configure(text="✔ 윈도우 기본 글꼴 사용")
        if save:
            self.save_now()

    def gpu_ready(self):
        """지금 고른 영상 형식을 그래픽카드로 변환할 수 있는지"""
        return bool(self.gpu_ok and self.gpu_ok[self.codec.get()])

    def use_gpu(self):
        return bool(self.gpu.get()) and self.gpu_ready()

    def on_gpu(self):
        if self.gpu.get():
            self.log("그래픽카드로 변환합니다. 보통 훨씬 빠르지만 파일이 조금 더 커질 수 있습니다. "
                     "(이때 「빠른 변환」은 쓰이지 않습니다)")
        self.on_sub_mode()

    def on_codec(self):
        if self.codec.get() == "h265":
            self.log("H.265는 용량이 더 작지만 변환이 더 오래 걸리고, 오래된 TV·기기에서는 재생되지 않을 수 있습니다. "
                     "영상 1개로 먼저 시험해 보세요.")
        self.on_sub_mode()

    def save_now(self):
        self.settings.update({"theme": self.theme_name, "sub_font": self.sub_font_path,
                              "preset": self.preset.get(), "codec": self.codec.get(), "fast": bool(self.fast.get()),
                              "gpu": bool(self.gpu.get()),
                              "sub_mode": self.sub_mode.get(),
                              "skip_existing": bool(self.skip_existing.get())})
        save_settings(self.settings)

    # ------------------------------------------------------------ 동작
    def log(self, text, tag=None):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", f"[{datetime.now():%H:%M:%S}] {text}\n", tag or ())
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def pick_folder(self):
        d = filedialog.askdirectory(title="영상이 들어 있는 폴더를 선택하세요 (여러 번 눌러 더 추가할 수 있습니다)")
        if d:
            self.add_folders([d])

    def on_drop(self, event):
        if self.is_running():
            return
        paths = [os.path.dirname(p) if os.path.isfile(p) else p for p in self.root.tk.splitlist(event.data)]
        self.add_folders([p for p in paths if os.path.isdir(p)])

    def add_folders(self, paths):
        """작업할 폴더를 목록에 더한다 (여러 개 가능)"""
        if self.is_running() or not paths:
            return
        folders = [] if self.batch_done else list(self.folders)  # 다 끝난 폴더는 새 작업에 섞지 않는다
        refused, changed = False, False
        for p in dict.fromkeys(os.path.normpath(p) for p in paths):
            if core.is_output_folder(p):
                refused = True
                continue
            folders, result = core.add_folder(folders, p)
            if result == "already":
                self.log(f"이미 목록에 들어 있는 폴더입니다: {p}")
            else:
                changed = True
                if result == "merged":
                    self.log(f"목록에 있던 하위 폴더를 '{p}' 하나로 합쳤습니다.")
        if changed:
            if self.batch_done and self.folders:
                self.log("작업이 끝난 폴더는 목록에서 빼고 새로 시작합니다.")
            self.set_folders(folders)
        if refused:
            messagebox.showwarning(APP_TITLE, f"'{core.OUTPUT_DIR_NAME}' 폴더는 결과물이 저장되는 곳이라 "
                                   "작업 대상으로 고를 수 없습니다.\n원본 영상이 있는 폴더를 골라 주세요.")

    def set_folders(self, folders):
        self.folders = list(folders)
        names = core.folder_names(self.folders)
        self.folder.set(self.folders[0] if len(names) == 1 else
                        f"폴더 {len(names)}개: " + ", ".join(names) if names else "")
        self.rescan()

    def popup(self, button, items):
        """단추 아래에 고르는 목록을 띄운다. items: [(글자, 할 일)], None은 구분선"""
        P = self.P
        m = tk.Menu(self.root, tearoff=0, font=self.f_base, bg=P["card"], fg=P["fg"],
                    activebackground=P["accent"], activeforeground=P["on_accent"])
        for it in items:
            if it is None:
                m.add_separator()
            else:
                m.add_command(label=it[0], command=it[1])
        self.menu = m
        try:
            m.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally:
            m.grab_release()

    def remove_items(self):
        """[폴더 빼기]를 눌렀을 때 고를 수 있는 것들"""
        items = [(f"빼기:  {f}", lambda f=f: self.set_folders([x for x in self.folders if x != f])) for f in self.folders]
        return items + [None, ("모두 비우기", lambda: self.set_folders([]))]

    def on_remove(self):
        if self.is_running():
            return
        if not self.folders:
            messagebox.showinfo(APP_TITLE, "목록에 폴더가 없습니다. 먼저 폴더를 추가해 주세요.")
        elif len(self.folders) == 1:
            self.set_folders([])
        else:
            self.popup(self.btn_remove, self.remove_items())

    def rescan(self):
        if self.is_running():
            return
        self.batch_done = False
        self.tree.delete(*self.tree.get_children())
        self.jobs = []
        self.reports = {}
        self.job_folder = []  # 영상마다 어느 폴더에서 왔는지 (self.folders의 순서)
        if not self.folders:
            self.count_label.config(text="폴더를 추가하면 영상을 자동으로 찾아 보여줍니다.")
            self.reset_progress_view()
            return
        self.root.config(cursor="watch")
        self.root.update_idletasks()
        names = core.folder_names(self.folders)
        try:
            for n, folder in enumerate(self.folders):
                if not os.path.isdir(folder):
                    self.log(f"폴더를 찾을 수 없어 건너뜁니다: {folder}", "error")
                    continue
                try:
                    found = core.scan(folder)
                except Exception as e:
                    self.log(f"폴더를 읽는 중 문제가 생겼습니다: {folder} ({e})", "error")
                    continue
                self.jobs += found
                self.job_folder += [n] * len(found)
                self.log(f"폴더 탐색: {folder} → 영상 {len(found)}개")
        finally:
            self.root.config(cursor="")
        for i, j in enumerate(self.jobs):
            n = self.job_folder[i]
            rel = os.path.relpath(j.video, self.folders[n])
            if len(self.folders) > 1:
                rel = os.path.join(names[n], rel)
            sub = os.path.basename(j.subtitle) if j.subtitle else "-"
            self.tree.insert("", "end", iid=str(i), values=(j.label_for(self.preset.get()), rel, sub, "대기"),
                             tags=("sub" if j.subtitle else "single",))
        n_sub = sum(1 for j in self.jobs if j.subtitle)
        where = f"폴더 {len(self.folders)}개에서 " if len(self.folders) > 1 else ""
        self.count_label.config(text=f"{where}영상 {len(self.jobs)}개를 찾았습니다  "
                                     f"(짝 자막 있음 {n_sub}개 / 없음 {len(self.jobs) - n_sub}개)"
                                     if self.jobs else "고른 폴더에서 영상 파일을 찾지 못했습니다.")
        self.reset_progress_view()

    def reset_progress_view(self):
        self.progress["value"] = 0
        self.file_progress["value"] = 0
        self.overall_label.config(text="전체 진행률 0%")
        self.queue_label.config(text=f"대기 중인 영상 {len(self.jobs)}개" if self.jobs else "")
        self.time_elapsed.config(text="⏱ 경과 00:00")
        self.time_left.config(text="⏳ 남은 시간 -")
        self.time_done.config(text="🏁 완료 예정 -")
        self.current_label.config(text="현재 작업: -")
        self.file_time.config(text="")

    def is_running(self):
        return self.worker is not None and self.worker.is_alive()

    def set_running(self, running):
        st = "disabled" if running else "normal"
        for w in [self.btn_start, self.btn_pick, self.btn_remove, self.btn_rescan] + self.opt_widgets:
            w.configure(state=st)
        self.btn_cancel.configure(state="normal" if running else "disabled")
        if not running:
            self.on_sub_mode(save=False)

    def start(self):
        if self.is_running():
            return
        if not (self.ffmpeg and self.ffprobe):
            self.ffmpeg, self.ffprobe = core.find_tool("ffmpeg"), core.find_tool("ffprobe")
            if not (self.ffmpeg and self.ffprobe):
                messagebox.showerror(APP_TITLE, "FFmpeg(영상 변환 도구)를 찾을 수 없어 시작할 수 없습니다.")
                return
        if not self.jobs:
            messagebox.showinfo(APP_TITLE, "먼저 영상이 들어 있는 폴더를 추가해 주세요.")
            return
        p, m, c, fast = self.preset.get(), self.sub_mode.get(), self.codec.get(), bool(self.fast.get())
        gpu = self.use_gpu() and p != "copy"
        if p == "copy":
            m = "soft"
        sub_font = self.sub_font_path if (m == "hard" and self.sub_font_path) else None
        if sub_font and not os.path.isfile(sub_font):
            messagebox.showwarning(APP_TITLE, "선택한 자막 폰트 파일을 찾을 수 없습니다. 자막 폰트를 다시 골라 주세요.")
            return
        for iid in self.tree.get_children():
            self.tree.set(iid, "status", "대기")
            self.tree.item(iid, tags=("sub" if self.jobs[int(iid)].subtitle else "single",))
        self.cancel_event.clear()
        self.statuses = {}
        self.reports = {}
        self.fill_report()
        self.set_running(True)
        self.reset_progress_view()
        self.estimator = core.TimeEstimator()
        self.file_start = None
        self.cur_index = None
        fnt = (" / 자막 폰트: " + core.font_label(sub_font)) if sub_font else ""
        how = "" if p == "copy" else f" / {core.CODECS[c]['label']}" + (
            " / 그래픽카드" if gpu else " / 빠른 변환" if fast else "")
        self.log(f"작업 시작: {len(self.jobs)}개 / {core.PRESETS[p]['label']}{how} / {core.SUB_MODES[m]}{fnt}")
        jobs = list(self.jobs)
        skip = self.skip_existing.get()

        def cb(event, **data):
            self.q.put((event, data))

        def work():
            try:
                core.run_batch(jobs, p, m, self.cancel_event, cb, skip, sub_font=sub_font, codec=c, fast=fast, gpu=gpu)
            except Exception:
                self.q.put(("crash", {"text": traceback.format_exc()}))
                self.q.put(("finished", {"summary": None}))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.tick()

    def cancel(self):
        if self.is_running():
            self.cancel_event.set()
            self.current_label.config(text="취소하는 중입니다… 잠시만 기다려 주세요.")
            self.btn_cancel.configure(state="disabled")

    def poll_queue(self):
        try:
            while True:
                event, d = self.q.get_nowait()
                self.handle(event, d)
        except queue.Empty:
            pass
        self.poll_job = self.root.after(100, self.poll_queue)

    def on_destroy(self, event):
        """창이 닫힐 때 예약된 화면 갱신을 모두 멈춤 (닫을 때 오류 메시지 방지)"""
        if event.widget is not self.root:
            return
        for attr in ("poll_job", "tick_job"):
            job = getattr(self, attr, None)
            if job:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    # ------------------------------------------------------------ 시간 표시
    def tick(self):
        """0.5초마다 경과/남은 시간을 새로 고침 (변환 도구가 조용할 때도 시계가 흐르게)"""
        self.update_time_labels()
        if self.is_running():
            self.tick_job = self.root.after(500, self.tick)
        else:
            self.tick_job = None

    def update_time_labels(self, final=False):
        est = self.estimator
        if not est:
            return
        now = time.time()
        self.time_elapsed.config(text=f"⏱ 경과 {core.fmt_duration(est.elapsed(now))}")
        if final:
            return
        rem = est.remaining(now)
        if rem is None:
            self.time_left.config(text="⏳ 남은 시간 계산 중…")
            self.time_done.config(text="🏁 완료 예정 계산 중…")
        else:
            self.time_left.config(text=f"⏳ 약 {core.fmt_duration(rem)} 남음")
            self.time_done.config(text=f"🏁 {core.fmt_clock(now + rem)} 완료 예정")
        if self.file_start is not None and self.cur_index is not None:
            fe = max(0.0, now - self.file_start)
            f = self.cur_fraction
            frem = ""
            if f >= 0.02 and fe >= 2:
                frem = f" · 약 {core.fmt_duration(fe * (1 - f) / f)} 남음"
            self.file_time.config(text=f"{int(f * 100)}% · {core.fmt_duration(fe)} 경과{frem}")

    def handle(self, event, d):
        total = len(self.jobs)
        if event == "start":
            i, j = d["index"], d["job"]
            self.cur_index, self.cur_fraction, self.file_start = i, 0.0, time.time()
            self.tree.set(str(i), "status", "작업 중… 0%")
            self.tree.see(str(i))
            self.current_label.config(text=f"현재 작업 ({i + 1}/{total}번째): {os.path.basename(j.video)}")
            self.queue_label.config(text=f"남은 영상 {total - i}개 (현재 포함) / 전체 {total}개")
            self.file_progress["value"] = 0
        elif event == "progress":
            i = d["index"]
            f = d["file_fraction"]
            self.cur_fraction = f
            pct = int(f * 100)
            self.tree.set(str(i), "status", f"작업 중… {pct}%")
            ov = d["overall"]
            if self.estimator:
                self.estimator.update(ov)
            self.progress["value"] = ov * 100
            self.file_progress["value"] = pct
            self.overall_label.config(text=f"전체 진행률 {ov * 100:.0f}%")
            self.update_time_labels()
        elif event == "done":
            i, st, msg = d["index"], d["status"], d["message"]
            self.statuses[i] = st
            self.reports[i] = dict(d["detail"], name=self.tree.set(str(i), "file"))
            self.fill_report()
            name = os.path.basename(self.jobs[i].video)
            self.tree.set(str(i), "status", STATUS_TEXT.get(st, st))
            if st == "error":
                self.tree.item(str(i), tags=("error",))
                self.log(f"실패 – {name}: {msg} (다음 파일로 넘어갑니다)", "error")
            else:
                self.log(f"{STATUS_TEXT.get(st, st)} – {name}: {msg}", "ok" if st in ("ok", "copied") else None)
        elif event == "advance":
            i, ov = d["index"], d["overall"]
            if self.estimator:
                st = self.statuses.get(i)
                if st in ("skipped", "error") or (st == "copied" and self.cur_fraction < 0.5):  # 미리 검사로 바로 복사
                    self.estimator.mark_skip(ov)  # 건너뛴 파일은 '작업 속도' 계산에서 제외
                else:
                    self.estimator.update(ov)
            self.progress["value"] = ov * 100
            self.overall_label.config(text=f"전체 진행률 {ov * 100:.0f}%")
            left = d.get("remaining_files", 0)
            self.queue_label.config(text=f"남은 영상 {left}개 / 전체 {total}개")
        elif event == "gpucheck":
            r = self.gpu_ok = d["result"]
            if r["h264"] or r["h265"]:
                self.log("그래픽카드 변환을 쓸 수 있습니다. 「추가 옵션」의 '그래픽카드로 변환'을 켜 보세요."
                         if not self.gpu.get() else "그래픽카드 변환을 쓸 준비가 되었습니다.", "ok")
            elif self.gpu.get() or "드라이버" in r["why"]:  # 쓰려던 사람에게만 알린다
                self.log("그래픽카드 변환을 쓸 수 없어 일반 방식으로 변환합니다. " + r["why"], "error")
            self.on_sub_mode(save=False)
        elif event == "newversion":
            self.new_version = d["tag"]
            if d["tag"]:
                self.subtitle_lbl.pack_forget()  # 좁은 창에서 단추 자리를 내준다
                self.btn_update.configure(text=f"🎁 새 버전 {d['tag']} 받기")
                self.btn_update.pack(side="left", padx=(0, 14), before=self.theme_caption)
                self.log(f"새 버전 {d['tag']}이 나왔습니다. 오른쪽 위 단추를 누르면 다운로드 페이지가 열립니다.", "ok")
        elif event == "fontcheck":
            self.show_font_check(d["path"], d["result"])
        elif event == "crash":
            self.log("예상하지 못한 문제가 생겼습니다: " + d["text"].strip().splitlines()[-1], "error")
        elif event == "finished":
            self.set_running(False)
            if self.tick_job:
                self.root.after_cancel(self.tick_job)
                self.tick_job = None
            self.update_time_labels(final=True)
            total_time = core.fmt_duration(self.estimator.elapsed()) if self.estimator else "--:--"
            self.file_time.config(text="")
            s = d.get("summary")
            if not s:
                self.current_label.config(text="작업이 중단되었습니다.")
                self.time_left.config(text="⏳ -")
                self.time_done.config(text="🏁 -")
                return
            if not s["cancelled"]:
                self.progress["value"] = 100
                self.file_progress["value"] = 100
                self.overall_label.config(text="전체 진행률 100%")
                self.time_left.config(text="⏳ 남은 시간 00:00")
                self.time_done.config(text=f"🏁 {core.fmt_clock(time.time())} 완료")
                self.queue_label.config(text=f"남은 영상 0개 / 전체 {total}개")
            else:
                self.time_left.config(text="⏳ 취소됨")
                self.time_done.config(text="🏁 -")
            head = "작업을 취소했습니다." if s["cancelled"] else "모든 작업이 끝났습니다!"
            body = (f"성공: {s['ok'] + s['copied']}개"
                    + (f" (그중 원본 복사 {s['copied']}개)" if s["copied"] else "")
                    + f"\n건너뜀: {s['skipped']}개\n실패: {s['error']}개\n걸린 시간: {total_time}")
            if s["error"]:
                body += f"\n\n실패 이유는 아래 '작업 기록' 칸과\n각 폴더의 '{core.OUTPUT_DIR_NAME}\\{core.LOG_FILE_NAME}'에 적혀 있습니다."
            self.current_label.config(text=head)
            self.batch_done = not s["cancelled"] and not s["error"]
            self.log(head + " " + " / ".join(x for x in body.split("\n")[:4] if x))
            if len(self.folders) > 1:
                self.log_folder_summary()
            messagebox.showinfo(APP_TITLE, head + "\n\n" + body)

    def open_result(self):
        if not self.folders:
            messagebox.showinfo(APP_TITLE, "먼저 폴더를 추가해 주세요.")
            return
        done = [d for d in dict.fromkeys(j.out_dir for j in self.jobs) if os.path.isdir(d)]
        if not done:
            messagebox.showinfo(APP_TITLE, "아직 결과 폴더가 만들어지지 않았습니다. 먼저 [시작]을 눌러 주세요.")
        elif len(done) == 1:
            os.startfile(done[0])
        else:  # 결과 폴더가 여러 개면 어느 것을 열지 고르게 한다
            items = [(d, lambda d=d: os.startfile(d)) for d in done[:20]]
            if len(done) > 20:
                items += [None, (f"그 밖에 {len(done) - 20}개는 원본 폴더 안에서 직접 열어 주세요", lambda: None)]
            self.popup(self.btn_open, items)

    # ------------------------------------------------------------ 자세한 결과 / 옵션 설명 창
    def make_window(self, title, w, h):
        win = tk.Toplevel(self.root, bg=self.P["bg"])
        win.title(title)
        w = min(int(w * self.scale), self.root.winfo_screenwidth() - 40)
        h = min(int(h * self.scale), self.root.winfo_screenheight() - 90)
        x = max(0, self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2)
        win.geometry(f"{w}x{h}+{x}+{max(0, min(self.root.winfo_rooty(), self.root.winfo_screenheight() - h - 80))}")
        win.transient(self.root)
        win.bind("<Escape>", lambda e: win.destroy())
        ttk.Button(win, text="닫기", command=win.destroy).pack(side="bottom", pady=(4, 10))
        return win

    def text_box(self, parent, height):
        """읽기 전용 글상자 (스크롤 포함)"""
        P = self.P
        box = ttk.Frame(parent)
        t = tk.Text(box, height=height, wrap="word", font=self.f_base, bd=0, highlightthickness=0, padx=14, pady=10,
                    bg=P["field"], fg=P["fg"], selectbackground=P["sel"], selectforeground=P["fg"], spacing3=3)
        sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.tag_configure("title", foreground=P["accent"], font=self.f_big, spacing1=8)
        return box, t

    def show_help(self):
        win = self.help_win = self.make_window("옵션 설명 - 빠른 변환과 H.265", 820, 700)
        box, t = self.text_box(win, 10)
        box.pack(fill="both", expand=True, padx=12, pady=(12, 4))
        for line in OPTION_HELP.split("\n"):
            t.insert("end", line.lstrip("# ") + "\n", "title" if line.startswith("#") else ())
        t.configure(state="disabled")

    def show_report(self):
        if self.report_win is not None and self.report_win.winfo_exists():
            self.report_win.destroy()
        win = self.report_win = self.make_window("자세한 결과", 1000, 640)
        self.report_total = ttk.Label(win, text="", font=self.f_label, justify="left")
        self.report_total.pack(anchor="w", padx=14, pady=(12, 6))
        box, self.report_text = self.text_box(win, 11)
        box.pack(side="bottom", fill="x", padx=12, pady=(6, 4))
        mid = ttk.Frame(win)
        mid.pack(fill="both", expand=True, padx=12)
        cols = (("file", "영상 파일", 330, "w"), ("src", "원본", 95, "e"), ("out", "결과", 95, "e"),
                ("saved", "용량 변화", 125, "e"), ("time", "걸린 시간", 95, "e"), ("status", "상태", 150, "w"))
        tv = self.report_tree = ttk.Treeview(mid, columns=[c[0] for c in cols], show="headings", height=4)
        for c, name, w, anchor in cols:
            tv.heading(c, text=name)
            tv.column(c, width=int(w * self.scale), stretch=c == "file", anchor=anchor)
        sb = ttk.Scrollbar(mid, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tv.pack(side="left", fill="both", expand=True)
        tv.bind("<<TreeviewSelect>>", lambda e: self.show_report_detail())
        self.fill_report()

    def fill_report(self):
        """열려 있는 [자세한 결과] 창을 최신 내용으로 채운다 (변환 중에도 하나씩 늘어남)"""
        if self.report_win is None or not self.report_win.winfo_exists():
            return
        tv, chosen = self.report_tree, self.report_tree.selection()
        tv.delete(*tv.get_children())
        src = out = 0
        for i, d in sorted(self.reports.items()):
            s, o = d.get("src"), d.get("out")
            if s and o:
                src, out = src + s["size"], out + o["size"]
            tv.insert("", "end", iid=str(i), values=(
                d["name"], core._mb(s["size"]) if s else "-", core._mb(o["size"]) if s and o else "-",
                core.fmt_saved(core.saved_percent(d)),
                core.fmt_duration(d["elapsed"]) if d["status"] in ("ok", "copied") else "-",
                STATUS_TEXT.get(d["status"], d["status"])))
        if src:
            pct = core.saved_percent({"src": {"size": src}, "out": {"size": out}})
            self.report_total.configure(text=f"합계: {core._mb(src)} → {core._mb(out)}   ({core.fmt_saved(pct)}, "
                                        f"{'절약한' if out <= src else '늘어난'} 용량 {core._mb(abs(src - out))})")
        else:
            self.report_total.configure(text="아직 결과가 없습니다. [시작]을 눌러 변환하면 여기에 영상별로 나타납니다.")
        keep = [x for x in chosen if tv.exists(x)] or list(tv.get_children())[:1]
        if keep:
            tv.selection_set(keep[0])
        self.show_report_detail()

    def show_report_detail(self):
        t, sel = self.report_text, self.report_tree.selection()
        t.configure(state="normal")
        t.delete("1.0", "end")
        if sel and int(sel[0]) in self.reports:
            d = self.reports[int(sel[0])]
            t.insert("end", os.path.basename(d["video"]) + "\n", "title")
            t.insert("end", "\n".join(core.detail_lines(d) + [f"결과: {d['message']}"]))
        t.configure(state="disabled")

    def log_folder_summary(self):
        """폴더가 여러 개일 때 폴더별 결과를 한 줄씩 남긴다"""
        for n, name in enumerate(core.folder_names(self.folders)):
            st = [self.statuses.get(i) for i, k in enumerate(self.job_folder) if k == n]
            ok, skip, err = sum(x in ("ok", "copied") for x in st), st.count("skipped"), st.count("error")
            left = len(st) - ok - skip - err
            self.log(f"  · {name}: 성공 {ok} / 건너뜀 {skip} / 실패 {err}" + (f" / 못 한 것 {left}" if left else ""),
                     "error" if err else None)

    def on_close(self):
        if self.is_running():
            if not messagebox.askyesno(APP_TITLE, "작업이 진행 중입니다. 취소하고 프로그램을 끌까요?"):
                return
            self.cancel_event.set()
            self.worker.join(timeout=10)
        self.save_now()
        self.root.destroy()

    def on_tk_error(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(ERROR_LOG, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now()}]\n{text}\n")
        except OSError:
            pass
        try:
            self.log(f"화면 처리 중 문제가 생겼지만 계속 사용할 수 있습니다: {val}", "error")
        except Exception:
            pass

    def run(self):
        self.root.mainloop()


def self_test(report_path, folder):
    """배포판 점검용: 영상자막합병기.exe --selftest 결과.json 영상폴더
    화면을 띄워 폰트·테마·FFmpeg 하드서브를 실제로 확인하고 결과를 json으로 남긴 뒤 종료합니다."""
    import json
    import threading
    r = {"app_dir": core.APP_DIR, "fonts_dir": core.FONTS_DIR, "res_dir": RES_DIR,
         "frozen": bool(getattr(sys, "frozen", False)), "has_dnd": HAS_DND}
    try:
        app = App()
        root = app.root
        root.update()
        r["title"] = root.title()
        r["ui_family"] = app.ui_family
        r["icon_exists"] = os.path.isfile(os.path.join(RES_DIR, "icon.ico"))
        r["ffmpeg"], r["ffprobe"] = core.find_tool("ffmpeg"), core.find_tool("ffprobe")
        r["sub_font_path"] = app.sub_font_path
        r["themes"] = {}
        for name in ("flow", "glow"):
            app.apply_theme(name, animate=False)
            root.update()
            r["themes"][name] = {"bg": root.cget("bg"), "titlebar_ok": list(getattr(app, "titlebar_ok", ()) or ())}
        r["font_check"] = {k: v for k, v in core.check_sub_font(app.sub_font_path, r["ffmpeg"]).items() if k != "log"}
        jobs = core.scan(folder)
        r["jobs"] = len(jobs)
        for key, codec in (("results", "h264"), ("results_h265", "h265")):  # 두 영상 형식 모두 실제로 변환
            events = []
            core.run_batch(jobs, "balanced", "hard", threading.Event(),
                           lambda ev, **d: events.append((ev, {k: v for k, v in d.items() if isinstance(v, (str, int, float))})),
                           skip_existing=False, sub_font=app.sub_font_path, codec=codec)
            r[key] = [d for ev, d in events if ev == "done"]
        root.destroy()
        r["ok"] = True
    except Exception:
        r["ok"] = False
        r["error"] = traceback.format_exc()
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest":
        self_test(sys.argv[2], sys.argv[3])
        sys.exit(0)
    try:
        App().run()
    except Exception:
        err = traceback.format_exc()
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(ERROR_LOG, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now()}]\n{err}\n")
        except OSError:
            pass
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(APP_TITLE, "프로그램을 시작하지 못했습니다.\n\n" + err[-800:])
        except Exception:
            pass
