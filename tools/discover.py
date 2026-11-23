# -*- coding: utf-8 -*-
"""盤點要檢核的頁面：從起始網址出發逐層跟連結（只讀取，不點擊、不送出）。

  discover.py <專案>
輸出 data/pages.json：每頁的網址、代號、版型鍵、是否為版型代表頁；另列出站外連結與同站但範圍外的連結。
"""
import hashlib, re, sys
from pathlib import Path
from urllib.parse import urljoin, urldefrag, urlparse
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, slug, template_key, launch, new_context, dismiss, wjson
from playwright.sync_api import sync_playwright

SKIP_EXT = re.compile(r"\.(jpg|jpeg|png|gif|webp|svg|pdf|zip|mp4|mp3|docx?|xlsx?|pptx?)(\?|$)", re.I)


def canon(u):
    u = urldefrag(u)[0]
    p = urlparse(u)
    p = p._replace(path=re.sub(r"/index\.(html?|php)$", "/", p.path))
    path = p.path if p.path.endswith("/") or "." in p.path.rsplit("/", 1)[-1] else p.path + "/"
    return p._replace(path=path).geturl()


def main():
    proj = project(sys.argv[1])
    cfg = load_site(proj)
    host = urlparse(cfg["start_url"]).netloc
    scope = cfg["scope_prefix"]
    start = canon(cfg["start_url"])
    queue, seen, pages, external, outscope, redirects = [start], {start}, [], {}, {}, []
    by_content, duplicates = {}, []
    with sync_playwright() as p:
        b = launch(p, cfg)
        ctx = new_context(b, cfg, cfg["main_viewport"])
        page = ctx.new_page()
        while queue and len(pages) < cfg["max_pages"]:
            u = queue.pop(0)
            try:
                r = page.goto(u, wait_until="load", timeout=60000)
                page.wait_for_timeout(2000)
                dismiss(page, cfg)
                final = canon(page.url)
                status = r.status if r else None
                links = page.evaluate("[...document.querySelectorAll('a[href]')].map(a => [a.href, (a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 60)])")
                title = page.title()
                body = page.evaluate("document.body.innerText")
            except Exception as e:
                pages.append({"url": u, "slug": slug(u), "status": None, "error": str(e).splitlines()[0][:200]})
                continue
            if final != u:
                redirects.append({"from": u, "to": final})
                if urlparse(final).netloc != host or not urlparse(final).path.startswith(scope) or final in [x["url"] for x in pages]:
                    continue
            # 同一個路徑只差參數（排序、篩選、追蹤參數），內容又完全相同時只算一頁
            digest = hashlib.sha1(re.sub(r"\s+", " ", body).encode()).hexdigest()
            key = (urlparse(final).path, digest)
            if key in by_content:
                duplicates.append({"url": final, "same_as": by_content[key]})
                continue
            by_content[key] = final
            pages.append({"url": final, "slug": slug(final), "status": status, "title": title, "template": template_key(final)})
            print(len(pages), status, final, flush=True)
            for href, text in links:
                h = urldefrag(href)[0]
                pu = urlparse(h)
                if pu.scheme not in ("http", "https"):
                    continue
                if pu.netloc == host:
                    h = canon(h)
                    pu = urlparse(h)
                else:
                    external.setdefault(h, {"url": h, "text": text, "from": []})["from"].append(final)
                    continue
                if not pu.path.startswith(scope):
                    outscope.setdefault(h, {"url": h, "text": text, "from": []})["from"].append(final)
                    continue
                if SKIP_EXT.search(pu.path) or any(x in h for x in cfg["exclude"]):
                    continue
                if h not in seen:
                    seen.add(h)
                    queue.append(h)
        b.close()
    # 每種版型挑第一頁當代表頁（代表頁會跑全部寬度）
    reps = set()
    for pg in pages:
        t = pg.get("template")
        if t and t not in reps and pg.get("status") and pg["status"] < 400:
            reps.add(t)
            pg["rep"] = True
    for v in list(external.values()) + list(outscope.values()):
        v["from"] = sorted(set(v["from"]))[:10]
    wjson(proj / "data" / "pages.json", {"start": start, "scope": scope, "pages": pages, "redirects": redirects, "duplicates": duplicates,
                                          "external_links": list(external.values()), "out_of_scope_links": list(outscope.values()),
                                          "truncated": bool(queue)})
    print(f"頁面 {len(pages)}，版型 {len(reps)}，站外連結 {len(external)}，範圍外同站連結 {len(outscope)}" + ("（已達頁數上限）" if queue else ""))


if __name__ == "__main__":
    main()
