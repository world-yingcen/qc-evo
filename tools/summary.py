# -*- coding: utf-8 -*-
"""把 scan.py 的自動偵測結果彙整成候選清單，並切出每個候選的局部截圖（紅框），給版面檢查員逐筆目視。

  summary.py <專案>
輸出：
  data/candidates.json        依類型分組、跨頁跨寬度去重後的候選（同一個元素在多個寬度出現只列一次，記下出現在哪些寬度）
  data/cand/<候選編號>.jpg     候選位置的局部截圖（從整頁截圖裁切，紅框標出元素）
  data/tiles/<頁面>__<寬度>__<n>.jpg   代表頁的整頁截圖切片（看整體版面、間距用）
不連網站。
"""
import statistics, sys
from urllib.parse import urlparse
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, rjson, wjson, VP_LABEL
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = 400_000_000
TYPES = {
    "overflowX": "橫向捲軸（內容超出畫面寬度）",
    "clipped": "文字被切掉",
    "overlap": "文字互相重疊",
    "brokenImg": "圖片無法載入",
    "distorted": "圖片被壓扁或拉長",
    "placeholder": "佔位文字或佔位圖",
    "emptyEls": "空白的標題、按鈕或連結（疑似掉字掉圖）",
    "foreign": "混進其他語系的文字",
    "smallText": "字太小",
    "edgeText": "手機版文字貼齊畫面邊緣",
    "emptyLinks": "沒有目的地的連結",
    "blankBands": "大片空白（疑似圖片或內容沒出來）",
    "gap": "區塊間距異常",
}


def crop(proj, slug, vp, dpr, boxes, out, pad=120):
    f = proj / "evidence" / "pages" / slug / f"{vp}_full.jpg"
    if not f.exists():
        return None
    im = Image.open(f).convert("RGB")
    W, H = im.size
    x0 = 0; x1 = W
    y0 = max(0, int(min(b["y"] for b in boxes) * dpr - pad * dpr))
    y1 = min(H, int(max(b["y"] + b["h"] for b in boxes) * dpr + pad * dpr))
    y1 = min(y1, y0 + int(1400 * dpr))
    c = im.crop((x0, y0, x1, max(y1, y0 + 10)))
    d = ImageDraw.Draw(c)
    for b in boxes:
        d.rectangle((b["x"] * dpr - 4, b["y"] * dpr - y0 - 4, (b["x"] + b["w"]) * dpr + 4, (b["y"] + b["h"]) * dpr - y0 + 4), outline=(255, 30, 30), width=max(3, int(3 * dpr)))
    if c.width > 1600:
        c = c.resize((1600, int(c.height * 1600 / c.width)))
    out.parent.mkdir(parents=True, exist_ok=True)
    c.save(out, quality=82)
    return str(out.relative_to(proj))


def tiles(proj, slug, vp, dpr, tile_h=1800):
    f = proj / "evidence" / "pages" / slug / f"{vp}_full.jpg"
    if not f.exists():
        return []
    im = Image.open(f).convert("RGB")
    out = []
    step = int(tile_h * dpr)
    for i, y in enumerate(range(0, im.height, step)):
        t = im.crop((0, y, im.width, min(im.height, y + step)))
        if t.width > 1440:
            t = t.resize((1440, int(t.height * 1440 / t.width)))
        elif dpr > 1:
            t = t.resize((int(t.width / dpr), int(t.height / dpr)))
        p = proj / "data" / "tiles" / f"{slug}__{vp}__{i:02d}.jpg"
        p.parent.mkdir(parents=True, exist_ok=True)
        t.save(p, quality=78)
        out.append(str(p.relative_to(proj)))
    return out


def main():
    proj = project(sys.argv[1])
    cfg = load_site(proj)
    site_host = urlparse(cfg["start_url"]).netloc
    pages = (rjson(proj / "data" / "pages.json") or {}).get("pages", [])
    url_of = {p["slug"]: p["url"] for p in pages}
    groups = defaultdict(lambda: {"vps": [], "items": []})
    console, http, failed_loads, fonts = defaultdict(set), defaultdict(set), [], defaultdict(set)
    gaps = []
    for f in sorted((proj / "data" / "auto").glob("*/*.json")):
        d = rjson(f)
        vp, s, dpr = d["viewport"], d["slug"], d.get("shot_dpr", d.get("dpr", 1))
        if d.get("error"):
            failed_loads.append({"page": s, "vp": vp, "error": d["error"]})
            continue
        if d.get("status") and d["status"] >= 400:
            failed_loads.append({"page": s, "vp": vp, "error": f"HTTP {d['status']}"})
        for c in d.get("console", []):
            console[c["text"][:200]].add(s)
        for h in d.get("http", []):
            # 站外的背景請求（防機器人驗證、流量分析、廣告）不是網站本身的錯誤
            if urlparse(h["url"]).netloc != site_host and h["type"] in ("fetch", "xhr", "ping", "beacon", "other", "websocket"):
                continue
            http[(h["url"][:300], h["status"], h["type"])].add(s)
        c = d.get("checks") or {}
        for ft in c.get("fontsFailed", []):
            fonts[ft].add(s)
        for t in TYPES:
            for it in c.get(t, []) or []:
                if t == "overlap":
                    key = (t, s, it["a"]["sel"], it["b"]["sel"]); bx = [it["a"]["box"], it["b"]["box"]]
                    text = it["a"]["text"][:60] + " ／ " + it["b"]["text"][:60]
                elif t == "blankBands":
                    key = (t, s, vp, it["y"]); bx = [{"x": 0, "y": it["y"], "w": c.get("vw", 1000), "h": it["h"]}]; text = f"高 {it['h']}px"
                else:
                    if t == "smallText" and len(it.get("text", "")) < 2:
                        continue
                    key = (t, s, it.get("sel"), (it.get("text") or it.get("src") or "")[:60]); bx = [it["box"]] if it.get("box") else []
                    text = (it.get("text") or it.get("src") or "")[:120]
                g = groups[key]
                g["vps"].append(vp)
                if not g["items"]:
                    g["items"].append({"type": t, "page": s, "url": url_of.get(s, d["url"]), "sel": it.get("sel") or "", "text": text,
                                       "detail": {k: v for k, v in it.items() if k not in ("sel", "box", "text", "a", "b")}, "box": bx, "vp": vp, "dpr": dpr})
        secs = [x for x in c.get("sections", []) if x.get("gapAbove") is not None]
        if len(secs) >= 3:
            med = statistics.median(max(0, x["gapAbove"]) for x in secs) or 1
            for x in secs:
                g = x["gapAbove"]
                if g < 8 or (g > max(240, med * 2.5)):
                    gaps.append({"type": "gap", "page": s, "url": d["url"], "vp": vp, "dpr": dpr, "sel": x["sel"], "text": x["firstText"],
                                 "detail": {"gap": g, "page_median": med}, "box": [{"x": 0, "y": x["contentTop"] - max(g, 0), "w": c.get("vw", 1000), "h": max(g, 8)}]})
    cands = []
    for key, g in groups.items():
        it = g["items"][0]
        it["vps"] = sorted(set(g["vps"]))
        cands.append(it)
    for gp in gaps:
        gp["vps"] = [gp["vp"]]
        cands.append(gp)
    # 同一類型同一段文字出現在很多頁（頁首頁尾共用元件），合併
    merged = {}
    for it in cands:
        k = (it["type"], it["sel"], it["text"][:60])
        if k in merged:
            merged[k]["also_pages"].append(it["page"])
            merged[k]["vps"] = sorted(set(merged[k]["vps"]) | set(it["vps"]))
        else:
            it["also_pages"] = []
            merged[k] = it
    cands = list(merged.values())
    order = list(TYPES)
    cands.sort(key=lambda x: (order.index(x["type"]), x["page"]))
    for i, it in enumerate(cands, 1):
        it["id"] = f"c{i:04d}"
        if it["box"] and i <= 600:
            it["crop"] = crop(proj, it["page"], it["vp"], it["dpr"], it["box"], proj / "data" / "cand" / f"{it['id']}.jpg")
        it.pop("dpr", None)
    reps = [p for p in pages if p.get("rep")]
    tile_index = {}
    for p in reps:
        for vp in (cfg["main_viewport"], cfg["mobile_viewport"]):
            auto = rjson(proj / "data" / "auto" / vp / f"{p['slug']}.json") or {}
            tile_index[f"{p['slug']}|{vp}"] = tiles(proj, p["slug"], vp, auto.get("shot_dpr", auto.get("dpr", 1)))
    by_type = defaultdict(int)
    for it in cands:
        by_type[TYPES[it["type"]]] += 1
    wjson(proj / "data" / "candidates.json", {
        "counts": dict(by_type), "candidates": cands, "failed_loads": failed_loads,
        "console_errors": [{"text": t, "pages": sorted(p)[:10], "page_count": len(p)} for t, p in sorted(console.items(), key=lambda kv: -len(kv[1]))],
        "http_errors": [{"url": u, "status": st, "type": ty, "pages": sorted(p)[:10], "page_count": len(p)} for (u, st, ty), p in sorted(http.items(), key=lambda kv: -len(kv[1]))],
        "fonts_failed": [{"font": f, "pages": sorted(p)[:10]} for f, p in fonts.items()],
        "tiles": tile_index, "viewport_labels": VP_LABEL})
    print("候選", len(cands), dict(by_type), "載入失敗", len(failed_loads), "主控台錯誤", len(console), "資源錯誤", len(http))


if __name__ == "__main__":
    main()
