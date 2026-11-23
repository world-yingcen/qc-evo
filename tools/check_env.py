# -*- coding: utf-8 -*-
"""確認執行環境：Python 套件、瀏覽器、圖片文字辨識。用 tools/sa check_env.py 執行。"""
import shutil, subprocess, sys
from pathlib import Path

ok = True
for mod in ("playwright", "PIL"):
    try:
        __import__(mod)
        print(f"[通過] Python 套件 {mod}")
    except ImportError:
        ok = False
        print(f"[缺少] Python 套件 {mod}：請執行 bash tools/setup.sh")
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", headless=True); print("[通過] 瀏覽器：Google Chrome")
        except Exception:
            b = p.chromium.launch(headless=True); print("[通過] 瀏覽器：Playwright Chromium")
        b.close()
except Exception as e:
    ok = False
    print("[失敗] 無法啟動瀏覽器：", str(e).splitlines()[0])
ocr = Path.home() / ".local/share/site-audit/ocr"
if ocr.exists():
    print("[通過] 圖片文字辨識（macOS 內建）")
elif shutil.which("swift"):
    print("[可用] 圖片文字辨識改用 swift 直譯模式（較慢）")
else:
    print("[略過] 沒有圖片文字辨識工具，圖片檢查只能靠 AI 目視")
print("環境可以使用" if ok else "環境還沒準備好")
sys.exit(0 if ok else 1)
