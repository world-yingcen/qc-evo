# -*- coding: utf-8 -*-
"""現場複查單一位置（唯讀）：重新開頁、找到元素、印出文字與樣式、截一張局部圖。子代理確認候選是不是誤報時用。

  peek.py <專案> <網址或路徑> [--vp d1440] [--text 文字 | --re 正規表示式 | --css 選擇器 | --img 圖片網址片段] [--nth 0]
          [--pre-click 選擇器] [--at 捲動高度] [--fulltext] [--links]
--vp：寬度代號（d1920、d1440、d1280、t1024、t768、m390、m360），預設主要寬度。
--text／--re／--css／--img：要找的元素（畫面上的文字、正規表示式、選擇器、圖片網址片段），--nth 指定第幾個。
  收合或隱藏中的元素找不到，要先用 --pre-click 點開頁籤、下拉選單或收合標題。
--at：捲到指定高度後拍目前畫面（捲動動畫區、整頁截圖拍不到的段落用）。
--fulltext：印出整頁文字（例如讀另一語系版本來對照）。--links：列出頁面上所有連結與狀態碼。
網址傳「/」代表檢核起始頁。同一個專案同時只有一個工具能開瀏覽器，其他人會自動排隊。
截圖存在 data/peek/<時間>.png，指令最後一行會印出路徑，可直接用 Read 檢視。
"""
import argparse, datetime, json, re, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, launch, new_context, dismiss, settle, abs_url, browser_lock
from annotate import HELPER, locator_js
from playwright.sync_api import sync_playwright


def status_of(url):
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Mozilla/5.0 site-audit"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return str(e)[:60]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("proj"); ap.add_argument("url")
    ap.add_argument("--vp"); ap.add_argument("--text"); ap.add_argument("--re"); ap.add_argument("--css"); ap.add_argument("--img")
    ap.add_argument("--nth", type=int, default=0); ap.add_argument("--pre-click"); ap.add_argument("--fulltext", action="store_true")
    ap.add_argument("--links", action="store_true")
    ap.add_argument("--at", type=int, help="捲到這個高度（像素）後拍目前畫面，看捲動動畫區或某一段版面用")
    a = ap.parse_args()
    proj = project(a.proj)
    cfg = load_site(proj)
    vp = a.vp or cfg["main_viewport"]
    url = cfg["start_url"] if a.url.strip() in ("", "/", ".") else abs_url(cfg, a.url)
    out = proj / "data" / "peek" / (datetime.datetime.now().strftime("%H%M%S_%f") + f"_{vp}.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    with browser_lock(proj), sync_playwright() as p:
        b = launch(p, cfg)
        page = new_context(b, cfg, vp).new_page()
        r = page.goto(url, wait_until="load", timeout=90000)
        page.wait_for_timeout(cfg["wait_ms"])
        dismiss(page, cfg)
        settle(page)
        dismiss(page, cfg, wait=False)
        print("狀態", r.status if r else None, "｜最後網址", page.url, "｜分頁標題", page.title())
        if a.pre_click:
            page.locator(a.pre_click).first.click(timeout=5000)
            page.wait_for_timeout(1500)
        page.evaluate(HELPER)
        bx = {k: getattr(a, k) for k in ("text", "re", "css", "img") if getattr(a, k)}
        if bx:
            bx["nth"] = a.nth
            js = locator_js(bx)
            info = page.evaluate(f"""(() => {{ const e = {js}; if (!e) return null; e.scrollIntoView({{block: 'center'}});
                const r = e.getBoundingClientRect(), s = getComputedStyle(e);
                return {{box: [Math.round(r.left + scrollX), Math.round(r.top + scrollY), Math.round(r.width), Math.round(r.height)],
                  text: (e.innerText || e.alt || e.value || '').trim().slice(0, 500), tag: e.tagName, cls: e.className && String(e.className).slice(0, 120),
                  fontSize: s.fontSize, fontFamily: s.fontFamily.slice(0, 80), fontWeight: s.fontWeight, lineHeight: s.lineHeight, color: s.color, letterSpacing: s.letterSpacing,
                  margin: s.margin, padding: s.padding, overflow: s.overflow, textOverflow: s.textOverflow,
                  src: e.currentSrc || e.src || '', natural: e.naturalWidth ? [e.naturalWidth, e.naturalHeight] : null,
                  scroll: [e.scrollWidth, e.clientWidth, e.scrollHeight, e.clientHeight]}}; }})()""")
            print(json.dumps(info, ensure_ascii=False, indent=1) if info else "找不到元素")
            page.wait_for_timeout(1000)
            if info:
                x, y, w, h = info["box"]
                vw = page.viewport_size["width"]
                page.screenshot(path=str(out), full_page=True, clip={"x": 0, "y": max(0, y - 220), "width": vw, "height": min(1400, h + 440)})
            else:
                page.screenshot(path=str(out))
        elif a.at is not None:
            page.evaluate(f"window.scrollTo(0, {a.at})")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(out))
        else:
            page.screenshot(path=str(out))
        if a.fulltext:
            print("----- 整頁文字 -----")
            print(page.evaluate("document.body.innerText"))
        if a.links:
            links = page.evaluate("[...document.querySelectorAll('a[href]')].map(a => [a.href, (a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 50)])")
            seen = set()
            for h, t in links:
                if h in seen or not h.startswith("http"):
                    continue
                seen.add(h)
                print(status_of(h), h, t)
        b.close()
    print("截圖", out)


if __name__ == "__main__":
    main()
