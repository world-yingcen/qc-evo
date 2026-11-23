# -*- coding: utf-8 -*-
"""連結檢查（只讀取，不送出）：站外連結、同站但不在檢核範圍的連結、每頁連結的原始寫法。

  links.py <專案>
輸出 data/links.json：
  broken      回應 400 以上或連不上的連結（社群網站常擋自動檢查，回 403／429 的會標「可能被擋」，請人工點一次）
  odd_href    原始寫法可疑的連結（網址重複拼接、空白、指到測試站或本機、http 混用）
  new_tab     站外連結沒有開新分頁，或站內連結開新分頁
"""
import re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, rjson, wjson

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
BLOCKY = ("facebook.com", "instagram.com", "linkedin.com", "x.com", "twitter.com", "threads.net", "tiktok.com")


def check(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, url
    except Exception as e:
        return "連不上：" + str(e)[:80], url


def main():
    proj = project(sys.argv[1])
    cfg = load_site(proj)
    pj = rjson(proj / "data" / "pages.json")
    host = urlparse(cfg["start_url"]).netloc
    targets = {x["url"]: x for x in pj.get("external_links", []) + pj.get("out_of_scope_links", [])}
    odd, new_tab = [], []
    crawled = {p["url"].split("#")[0].rstrip("/") for p in pj["pages"]}
    for f in sorted((proj / "data" / "struct").glob("*.json")):
        st = rjson(f)
        for l in st.get("links", []):
            raw, href = l.get("raw") or "", l.get("href") or ""
            why = []
            if re.search(r"https?://[^ ]*https?://", href) or re.search(r"/https?:/", href):
                why.append("網址重複拼接")
            if re.search(r"\s", raw.strip()):
                why.append("網址含空白")
            if re.search(r"localhost|127\.0\.0\.1|192\.168\.|staging|\.test/|\.local/|dev\.", href):
                why.append("指到測試站或本機")
            if href.startswith("http://") and cfg["start_url"].startswith("https://"):
                why.append("用 http 而不是 https")
            if why:
                odd.append({"page": f.stem, "text": l.get("text"), "raw": raw, "href": href, "why": why})
            u = urlparse(href)
            if u.scheme in ("http", "https") and u.netloc == host:
                h = href.split("#")[0]
                if h and h.rstrip("/") not in crawled and h not in targets:
                    targets[h] = {"url": h, "text": l.get("text"), "from": [f.stem]}
            if u.scheme in ("http", "https"):
                ext = u.netloc != host
                if ext and l.get("target") != "_blank":
                    new_tab.append({"page": f.stem, "text": l.get("text"), "href": href, "why": "站外連結沒有開新分頁"})
                if ext and href not in targets:
                    targets[href] = {"url": href, "text": l.get("text"), "from": [f.stem]}
    # 原始碼（還沒執行程式前）裡的連結：瀏覽器載入後被程式修正過的錯誤網址，搜尋引擎與分享預覽仍會讀到
    def raw_hrefs(url):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                return url, r.read(5_000_000).decode("utf-8", "ignore")
        except Exception:
            return url, ""
    with ThreadPoolExecutor(4) as ex:
        for url, html in ex.map(raw_hrefs, [p["url"] for p in pj["pages"]]):
            for m in re.finditer(r"""href\s*=\s*["']([^"']+)["']""", html):
                h = m.group(1)
                if re.search(r"https?://[^\s]*https?://", h) or re.search(r"/https?:/", h):
                    odd.append({"page": next((p["slug"] for p in pj["pages"] if p["url"] == url), url), "text": "（原始碼）",
                                "raw": h, "href": h, "why": ["原始碼裡的網址重複拼接（瀏覽器載入後可能被程式修正，但搜尋引擎讀到的是錯的）"]})
    with ThreadPoolExecutor(6) as ex:
        res = dict(zip(targets, ex.map(check, targets)))
    broken = []
    for u, (st, final) in res.items():
        if isinstance(st, int) and st < 400:
            continue
        blocked = any(b in u for b in BLOCKY) and (st in (403, 429, 999) or not isinstance(st, int))
        rec = {**targets[u], "status": st, "maybe_blocked": blocked}
        if "CERTIFICATE_VERIFY_FAILED" in str(st):
            rec["status"] = "工具的憑證檢查失敗（主機名稱含底線等，瀏覽器通常可以正常開啟），請用 peek.py 確認"
            rec["need_browser_check"] = True
        broken.append(rec)
    # 盤點時就打不開的站內頁面（例如連到不存在的 privacy.html）
    for pg in pj["pages"]:
        if not pg.get("status") or pg["status"] >= 400:
            src = [x["from"] for x in pj.get("redirects", []) if x["to"] == pg["url"]]
            broken.append({"url": pg["url"], "text": pg.get("title", ""), "from": src, "status": pg.get("status") or pg.get("error", "打不開"),
                           "maybe_blocked": False, "found_by": "盤點頁面時"})
    # 只保留每種原因的前幾筆（頁尾共用連結會在每一頁重複）
    dedup = {}
    for o in odd:
        dedup.setdefault((o["raw"], tuple(o["why"])), {**o, "pages": []})["pages"].append(o["page"])
    nt = {}
    for o in new_tab:
        nt.setdefault(o["href"], {**o, "pages": []})["pages"].append(o["page"])
    wjson(proj / "data" / "links.json", {"checked": len(res), "broken": broken, "odd_href": list(dedup.values()), "new_tab": list(nt.values())})
    print(f"檢查 {len(res)} 個連結，有問題 {len(broken)}（其中可能被社群網站擋 {sum(1 for b in broken if b['maybe_blocked'])}），可疑寫法 {len(dedup)}，站外未開新分頁 {len(nt)}")


if __name__ == "__main__":
    main()
