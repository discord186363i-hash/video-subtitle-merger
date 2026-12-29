# -*- coding: utf-8 -*-
"""깃허브의 윈도우 컴퓨터에서 프로그램 화면 사진을 찍습니다. (README용 + 작은 화면 배치 확인용)
사용: python screenshot.py <저장 폴더>      app.pyw를 띄워 그 창만 찍습니다.
클라우드 작업 환경에서는 결과 파일을 내려받을 수 없어서, 실행 기록에도 글자(base64)로 남깁니다."""
import base64
import ctypes
import ctypes.wintypes as wt
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
out = os.path.abspath(sys.argv[1])
os.makedirs(out, exist_ok=True)
sys.dont_write_bytecode = True
os.environ["APPDATA"] = tempfile.mkdtemp()
loader = importlib.machinery.SourceFileLoader("app", os.path.join(ROOT, "app.pyw"))
spec = importlib.util.spec_from_loader("app", loader)
app = importlib.util.module_from_spec(spec)
loader.exec_module(app)
from PIL import ImageGrab  # app이 화면 배율을 설정한 뒤에 불러온다

app.find_new_version = lambda: None

# 보기용 영상 목록
vids = "C:\\내 영상"
os.makedirs(vids, exist_ok=True)
for name, sub in (("여행 브이로그.mp4", "srt"), ("요리 강좌 1편.mkv", "smi"), ("가족 모임.mov", None), ("강의 녹화.mp4", "ass")):
    p = os.path.join(vids, name)
    open(p, "wb").close()
    if sub:
        open(os.path.splitext(p)[0] + "." + sub, "w", encoding="utf-8").close()

a = app.App()


def settle(sec=1.2):
    end = time.time() + sec
    while time.time() < end:
        a.root.update()
        time.sleep(0.02)


def shot(name):
    a.root.lift()
    a.root.attributes("-topmost", True)
    settle()
    hwnd = ctypes.windll.user32.GetParent(a.root.winfo_id())
    r = wt.RECT()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r))  # 그림자를 뺀 창 크기
    path = os.path.join(out, name + ".png")
    ImageGrab.grab((r.left, r.top, r.right, r.bottom)).quantize(192).save(path, optimize=True)
    cut = {n: w.winfo_reqheight() - w.winfo_height() for n, w in (("설정", a.f3), ("실행", a.f4))}
    print(f"[{name}] 창 {a.root.winfo_width()}x{a.root.winfo_height()} 작은화면배치={a.compact} 잘림={cut} "
          f"가로넘침={a.extra_row.winfo_reqwidth() - a.extra_row.winfo_width()} 목록높이={a.tree.winfo_height()} 줄높이={a.row_h} "
          f"화면={a.root.winfo_screenwidth()}x{a.root.winfo_screenheight()} 필요높이={a.full_height}")
    print(f"BASE64:{name}:" + base64.b64encode(open(path, "rb").read()).decode())


a.root.geometry("+20+10")
settle(3)
a.add_folders([vids])
for theme in ("glow", "flow"):
    a.apply_theme(theme, animate=False)
    a.set_titlebar(app.THEMES[theme])
    shot("screenshot-" + theme)
a.root.geometry("1120x688")
shot("small-1120x688")
a.root.geometry("900x640")
shot("small-900x640")
a.root.destroy()
