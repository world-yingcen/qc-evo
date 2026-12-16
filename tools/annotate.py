# -*- coding: utf-8 -*-
"""依 issues_draft.json 每個問題的 shots 產生證據截圖：原圖＋標註版（紅框、編號、說明）。唯讀，不送出任何表單。

  annotate.py <專案> [問題編號,問題編號]

shots 的兩種寫法（欄位說明見 .claude/skills/site-audit/reference/問題清單格式.md）：
  網頁截圖：{"page": "/en/about/", "vp": "d1440", "boxes": [{"text": "Dimo unto", "note": "Dimo 應為 Demo"}], "pad": 170}
           框的定位：text（畫面上的一段文字）、re（正規表示式）、css（選擇器，可加 nth）、img（圖片網址的一部分）、rect（[x,y,w,h] 頁面座標）
           開分頁或展開收合內容：pre_click（選擇器，只能點頁籤、收合、輪播切換，不能點送出類按鈕）、pre_wait（毫秒）
  圖片截圖：{"image": "img012", "boxes": [{"ocr": "STARBUCKS", "note": "杯身印有其他品牌"}]}
           框的定位：ocr（圖上辨識到的文字）、rect（[x,y,w,h] 原圖像素）
輸出 evidence/issues/<編號>/<編號>_<n>_<寬度或圖片編號>.png 與 _annotated.png，結果寫在 data/annotate_result.json（找不到的框會列在 missing）。
"""
import base64, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, rjson, wjson, launch, new_context, dismiss, settle, abs_url, browser_lock, VIEWPORTS, verified_shots
from playwright.sync_api import sync_playwright

HELPER = r"""
window.__vis = e => { const r = e.getBoundingClientRect(); if (r.width < 4 || r.height < 4) return false;
  for (let x = e; x && x.nodeType === 1; x = x.parentElement) { const s = getComputedStyle(x);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) < 0.05) return false;
    if (/rect\(0(px)?,? 0(px)?,? 0(px)?,? 0(px)?\)/.test(s.clip) || s.clipPath === 'inset(50%)') return false; }
  return true; };
window.__T = (re, nth = 0) => {
  const all = [...document.querySelectorAll('body *')].filter(e => {
    if (/^(SCRIPT|STYLE|NOSCRIPT)$/.test(e.tagName)) return false;
    const t = (e.innerText || e.value || '').trim();
    if (!re.test(t) || !__vis(e)) return false;
    return ![...e.children].some(c => re.test((c.innerText || '').trim()));
  });
  return all[nth];
};
window.__Q = (sel, nth = 0) => [...document.querySelectorAll(sel)].filter(__vis)[nth];
window.__I = (part, nth = 0) => [...document.querySelectorAll('img, *')].filter(e => {
  if (!__vis(e)) return false;
  if (e.tagName === 'IMG') return (e.currentSrc || e.src || '').includes(part);
  const bg = getComputedStyle(e).backgroundImage; return bg && bg !== 'none' && bg.includes(part);
})[nth];
"""
MARK = r"""
(boxes) => {
  boxes.forEach((b, i) => {
    const d = document.createElement('div'); d.className = '__mk';
    Object.assign(d.style, {position: 'absolute', left: (b.x - 6) + 'px', top: (b.y - 6) + 'px', width: (b.w + 12) + 'px', height: (b.h + 12) + 'px',
      border: '3px solid #ff2d2d', boxShadow: '0 0 0 2px rgba(255,255,255,.9), 0 0 14px rgba(255,45,45,.9)', borderRadius: '6px', zIndex: 2147483646, pointerEvents: 'none', boxSizing: 'border-box'});
    const t = document.createElement('div'); t.className = '__mk';
    t.textContent = (i + 1) + '  ' + b.note;
    const clash = boxes.slice(0, i).some(o => Math.abs(o.y - b.y) < 60 && Math.abs(o.x - b.x) < 620);
    const above = b.y > 60 && !clash;
    const W = document.documentElement.clientWidth;
    Object.assign(t.style, {position: 'absolute', left: Math.max(4, Math.min(b.x - 6, W - 230)) + 'px', top: (above ? b.y - 40 : b.y + b.h + 10) + 'px', maxWidth: Math.max(220, Math.min(560, W - b.x - 8)) + 'px',
      background: '#ff2d2d', color: '#fff', font: '700 15px/1.35 -apple-system, "PingFang TC", "Noto Sans TC", sans-serif', padding: '5px 10px', borderRadius: '5px',
      zIndex: 2147483647, pointerEvents: 'none', boxShadow: '0 2px 8px rgba(0,0,0,.6)', letterSpacing: '0', textTransform: 'none', fontVariant: 'normal', whiteSpace: 'normal'});
    document.body.append(d, t);
  });
}
"""
HIDE_FIXED = """() => document.querySelectorAll('body *').forEach(e => { const p = getComputedStyle(e).position;
  if ((p === 'fixed' || p === 'sticky') && !e.dataset.qaHid && !e.dataset.qaTarget && !e.querySelector('[data-qa-target]') && !e.closest('[data-qa-target]')) { e.dataset.qaHid = e.style.visibility || 'x'; e.style.visibility = 'hidden'; } })"""
SHOW_FIXED = """() => document.querySelectorAll('[data-qa-hid]').forEach(e => { e.style.visibility = e.dataset.qaHid === 'x' ? '' : e.dataset.qaHid; delete e.dataset.qaHid; })"""


def locator_js(bx):
    nth = int(bx.get("nth", 0))
    if "text" in bx:
        return f"__T(new RegExp({json.dumps(re.escape(bx['text']))}), {nth})"
    if "re" in bx:
        return f"__T(new RegExp({json.dumps(bx['re'])}, 'i'), {nth})"
    if "css" in bx:
        return f"__Q({json.dumps(bx['css'])}, {nth})"
    if "img" in bx:
        return f"__I({json.dumps(bx['img'])}, {nth})"
    return bx.get("js", "null")


def page_shot(page, cfg, proj, iid, n, s, result):
    vp = s.get("vp", cfg["main_viewport"])
    key = f"{iid}_{n}_{vp}"
    out = proj / "evidence" / "issues" / iid
    out.mkdir(parents=True, exist_ok=True)
    page.goto(cfg["start_url"] if s["page"].strip() in ("", "/", ".") else abs_url(cfg, s["page"]), wait_until="load", timeout=90000)
    page.wait_for_timeout(s.get("wait", 2000))
    dismiss(page, cfg)
    # 先把整頁捲一遍，讓捲動進場動畫的區塊都出現，否則透明中的元素會找不到
    settle(page)
    dismiss(page, cfg, wait=False)
    page.evaluate(HELPER)
    if s.get("pre_click"):
        try:
            page.locator(s["pre_click"]).first.click(timeout=5000)
        except Exception as e:
            result.setdefault("_errors", []).append(f"{key} pre_click：{str(e).splitlines()[0][:120]}")
        page.wait_for_timeout(s.get("pre_wait", 1500))
    vw, vh = page.viewport_size["width"], page.viewport_size["height"]
    boxes, missing, first = [], [], True
    for bx in s.get("boxes", []):
        if "rect" in bx:
            x, y, w, h = bx["rect"]
            boxes.append({"x": x, "y": y, "w": w, "h": h, "note": bx["note"]})
            continue
        js = locator_js(bx)
        if first:
            page.evaluate(f"(() => {{ const e = {js}; if (e) e.scrollIntoView({{block: 'center'}}); }})()")
            page.wait_for_timeout(s.get("scroll_wait", 1200))
            first = False
        r = page.evaluate(f"""(() => {{ const e = {js}; if (!e) return null; e.dataset.qaTarget = '1'; const r = e.getBoundingClientRect();
            return {{x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height, text: (e.innerText || e.alt || e.value || '').trim().slice(0, 200)}}; }})()""")
        if not r:
            missing.append(bx)
            continue
        r["note"] = bx["note"]
        boxes.append(r)
    if s.get("clip"):
        cx, cy, cw, ch = s["clip"]
    elif boxes:
        pad = s.get("pad", 170)
        y0 = max(0, min(q["y"] for q in boxes) - pad)
        y1 = max(q["y"] + q["h"] for q in boxes) + pad
        cx, cy, cw, ch = 0, y0, vw, min(y1 - y0, s.get("max_h", 1500))
    else:
        cx, cy, cw, ch = 0, page.evaluate("scrollY"), vw, vh
    doc_h = page.evaluate("document.documentElement.scrollHeight")
    ch = max(50, min(ch, doc_h - cy))
    clip = {"x": cx, "y": cy, "width": cw, "height": ch}
    if not s.get("keep_fixed"):
        page.evaluate(HIDE_FIXED)
    page.screenshot(path=str(out / f"{key}.png"), clip=clip, full_page=True)
    if boxes:
        page.evaluate(MARK, boxes)
        page.screenshot(path=str(out / f"{key}_annotated.png"), clip=clip, full_page=True)
        page.evaluate("document.querySelectorAll('.__mk').forEach(e => e.remove())")
    page.evaluate(SHOW_FIXED)
    page.evaluate("document.querySelectorAll('[data-qa-target]').forEach(e => delete e.dataset.qaTarget)")
    result[key] = {"id": iid, "page": s["page"], "vp": vp, "boxes": boxes, "missing": missing, "clip": clip}
    print(key, "框", len(boxes), "找不到", len(missing), flush=True)


def image_shot(b, cfg, proj, iid, n, s, imgs, result):
    im = imgs.get(s["image"])
    key = f"{iid}_{n}_{s['image']}"
    if not im or not im.get("file"):
        result[key] = {"id": iid, "error": "找不到這張圖片的檔案"}
        print(key, "找不到圖片", flush=True)
        return
    out = proj / "evidence" / "issues" / iid
    out.mkdir(parents=True, exist_ok=True)
    src = proj / im["file"]
    W, H = im.get("w", 1200), im.get("h", 800)
    scale = min(1.0, 1100 / max(W, 1))
    boxes, missing = [], []
    for bx in s.get("boxes", []):
        if "rect" in bx:
            x, y, w, h = bx["rect"]
        else:
            pat = re.compile(re.escape(bx.get("ocr", "")), re.I)
            hit = [l for l in im.get("ocr_lines", []) if pat.search(l["text"])]
            if not hit:
                missing.append(bx)
                continue
            x, y, w, h = hit[int(bx.get("nth", 0)) if int(bx.get("nth", 0)) < len(hit) else 0]["box"]
        boxes.append({"x": x * scale + 20, "y": y * scale + 60, "w": w * scale, "h": h * scale, "note": bx["note"]})
    mime = "image/png" if src.suffix.lower() == ".png" else "image/webp" if src.suffix.lower() == ".webp" else "image/jpeg"
    data = base64.b64encode(src.read_bytes()).decode()
    ctx = b.new_context(viewport={"width": int(W * scale) + 40, "height": int(H * scale) + 140})
    page = ctx.new_page()
    page.set_content(f"<body style='margin:0;padding:60px 20px 80px;background:#2b2b2b'><img src='data:{mime};base64,{data}' style='display:block;width:{int(W * scale)}px'></body>")
    page.wait_for_timeout(500)
    page.screenshot(path=str(out / f"{key}.png"), full_page=True)
    if boxes:
        page.evaluate(MARK, boxes)
        page.screenshot(path=str(out / f"{key}_annotated.png"), full_page=True)
    ctx.close()
    result[key] = {"id": iid, "image": s["image"], "boxes": boxes, "missing": missing}
    print(key, "框", len(boxes), "找不到", len(missing), flush=True)


def main():
    proj = project(sys.argv[1])
    cfg = load_site(proj)
    only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
    draft = rjson(proj / "issues_draft.json")
    if not draft:
        sys.exit("找不到 issues_draft.json")
    imgs = {i["id"]: i for i in (rjson(proj / "data" / "images.json") or {}).get("images", [])}
    if not only:
        # 完整重跑：清掉舊截圖，避免改編號後留下對不上的資料夾
        import shutil
        shutil.rmtree(proj / "evidence" / "issues", ignore_errors=True)
    rp = proj / "data" / "annotate_result.json"
    result = rjson(rp, {}) if only else {}
    if only:
        result = {k: v for k, v in result.items() if k == "_errors" or v.get("id") not in only}
        result["_errors"] = [e for e in result.get("_errors", []) if e.split("_", 1)[0] not in only]
    wjson(rp, result)
    with browser_lock(proj), sync_playwright() as p:
        b = launch(p, cfg)
        ctxs = {}
        for it in draft["issues"]:
            if only and it["id"] not in only:
                continue
            for n, s in enumerate(it.get("shots", []), 1):
                try:
                    if "image" in s:
                        image_shot(b, cfg, proj, it["id"], n, s, imgs, result)
                    else:
                        vp = s.get("vp", cfg["main_viewport"])
                        if vp not in ctxs:
                            ctxs[vp] = new_context(b, cfg, vp).new_page()
                        page_shot(ctxs[vp], cfg, proj, it["id"], n, s, result)
                except Exception as e:
                    result.setdefault("_errors", []).append(f"{it['id']}_{n}：{str(e).splitlines()[0][:200]}")
                    print("錯誤", it["id"], n, str(e).splitlines()[0][:200], flush=True)
        b.close()
    wjson(rp, result)
    verified_shots(proj, cfg, draft["issues"], result)


if __name__ == "__main__":
    main()
