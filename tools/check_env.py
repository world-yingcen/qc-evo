# -*- coding: utf-8 -*-
"""確認執行環境：Python 套件、瀏覽器、圖片文字辨識。用 tools/sa check_env.py 執行。"""
import shutil, sys
from pathlib import Path

ok = True
for mod in ("playwright.sync_api", "PIL", "openpyxl"):
    try:
        __import__(mod)
        print(f"[通過] Python 套件 {mod}")
    except ImportError:
        ok = False
        print(f"[缺少] Python 套件 {mod}")
if ok:
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            errors = []
            for channel, name in (("chrome", "Google Chrome"), (None, "Playwright Chromium")):
                try:
                    browser = p.chromium.launch(channel=channel, headless=True)
                except Exception as exc:
                    errors.append(str(exc))
                    continue
                browser.close()
                print(f"[通過] 瀏覽器：{name}")
                break
            else:
                if all("doesn't exist" in e or "is not found" in e for e in errors):
                    print("[缺少] 找不到 Chrome 與 Chromium")
                    sys.exit(4)
                raise RuntimeError(errors[0])
    except Exception as exc:
        print("[啟動失敗]", str(exc).splitlines()[0])
        print("請先確認沙盒或系統權限，允許啟動瀏覽器後重試。若仍失敗請檢查瀏覽器啟動紀錄。")
        sys.exit(3)
ocr = Path.home() / ".local/share/site-audit/ocr"
if ocr.exists():
    print("[通過] 圖片文字辨識（macOS 內建）")
elif shutil.which("swift"):
    print("[可用] 圖片文字辨識改用 swift 直譯模式（較慢）")
else:
    print("[略過] 沒有圖片文字辨識工具，圖片檢查只能靠 AI 目視")
print("環境可以使用" if ok else "環境還沒準備好")
sys.exit(0 if ok else 4)
