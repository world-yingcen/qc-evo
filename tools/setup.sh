#!/bin/bash
# 第一次使用前執行一次：建立獨立的 Python 環境、安裝瀏覽器自動化套件、編譯圖片文字辨識工具。
# 不會改動系統設定；所有東西裝在 ~/.local/share/site-audit/ 底下。
set -e
HOME_DIR="$HOME/.local/share/site-audit"
VENV="$HOME_DIR/venv"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME_DIR"
echo "[1/4] 建立 Python 環境：$VENV"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
echo "[2/4] 安裝套件（playwright、pillow、openpyxl）"
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q playwright pillow openpyxl
echo "[3/4] 確認瀏覽器"
if [ -d "/Applications/Google Chrome.app" ]; then
  echo "    使用本機的 Google Chrome"
else
  echo "    沒有 Google Chrome，改下載 Playwright 內建的 Chromium"
  "$VENV/bin/python" -m playwright install chromium
fi
echo "[4/4] 編譯圖片文字辨識工具（使用 macOS 內建文字辨識）"
if command -v swiftc >/dev/null 2>&1; then
  swiftc -O "$HERE/ocr.swift" -o "$HOME_DIR/ocr" 2>/dev/null && echo "    完成：$HOME_DIR/ocr" || echo "    編譯失敗，會改用較慢的 swift 直譯模式"
else
  echo "    找不到 swiftc（需要 Xcode Command Line Tools：xcode-select --install），圖片文字辨識會略過"
fi
"$VENV/bin/python" "$HERE/check_env.py"
