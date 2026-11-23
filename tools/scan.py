# -*- coding: utf-8 -*-
"""逐頁、逐寬度的唯讀掃描：整頁截圖＋版面自動偵測＋文字與圖片清單。

  scan.py <專案> [--vp d1440,m390] [--pages all|reps|代號,代號]
預設：全部頁面跑主要寬度與手機寬度；版型代表頁跑設定檔的全部寬度。
輸出：
  evidence/pages/<頁面代號>/<寬度>_full.jpg      整頁截圖
  data/auto/<寬度>/<頁面代號>.json               自動偵測結果
  data/text/<頁面代號>.txt                       頁面文字（主要寬度）
  data/struct/<頁面代號>.json                    標題、按鈕、連結、圖片說明、分頁標題（主要寬度）
只做開頁、捲動、讀取、截圖；只會按設定檔列出的彈窗關閉鈕，不填表單、不送出。
"""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (project, load_site, load_pages, launch, new_context, dismiss, settle, wjson, VIEWPORTS, HANS_ONLY)
from playwright.sync_api import sync_playwright

CHECK_JS = r"""
(opt) => {
  const vw = document.documentElement.clientWidth;
  const sx = window.scrollX, sy = window.scrollY;
  const path = el => {
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && parts.length < 5; e = e.parentElement) {
      let s = e.tagName.toLowerCase();
      if (e.id) { s += '#' + e.id; parts.unshift(s); break; }
      const c = (e.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean).slice(0, 3).join('.');
      if (c) s += '.' + c;
      parts.unshift(s);
    }
    return parts.join(' > ');
  };
  const box = r => ({x: Math.round(r.left + sx), y: Math.round(r.top + sy), w: Math.round(r.width), h: Math.round(r.height)});
  const shown = el => {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) < 0.05) return false;
    }
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const clipRect = el => {
    let r = el.getBoundingClientRect();
    let c = {left: r.left, top: r.top, right: r.right, bottom: r.bottom};
    for (let e = el.parentElement; e && e !== document.documentElement; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (/(hidden|clip|auto|scroll)/.test(s.overflowX + s.overflowY)) {
        const p = e.getBoundingClientRect();
        if (/(hidden|clip|auto|scroll)/.test(s.overflowX)) { c.left = Math.max(c.left, p.left); c.right = Math.min(c.right, p.right); }
        if (/(hidden|clip|auto|scroll)/.test(s.overflowY)) { c.top = Math.max(c.top, p.top); c.bottom = Math.min(c.bottom, p.bottom); }
      }
    }
    return c;
  };
  const fixedish = e => { for (let x = e; x && x.nodeType === 1; x = x.parentElement) { const p = getComputedStyle(x).position; if (p === 'fixed' || p === 'sticky') return true; } return false; };
  // 別的語系的文字
  const hansSet = new Set(opt.hans.split(''));
  const foreignTest = {
    cjk: t => /[㐀-鿿぀-ヿ가-힯！-～、-】]/.test(t),
    hans: t => [...t].some(ch => hansSet.has(ch)) || /[぀-ヿ가-힯]/.test(t),
    kana_hangul: t => /[぀-ヿ가-힯]/.test(t),
    hangul: t => /[가-힯]/.test(t),
    kana: t => /[぀-ヿ]/.test(t),
  }[opt.foreign] || (() => false);
  const foreignChars = t => opt.foreign === 'hans' ? [...new Set([...t].filter(ch => hansSet.has(ch)))].join('') : '';
  const PLACEHOLDER = /lorem ipsum|dolor sit amet|placeholder|sample text|\{\{[^}]*\}\}|\$\{[^}]*\}|\bundefined\b|\bNaN\b|\[object Object\]|\bTODO\b|\bTBD\b|xxx{2,}|○○|ＸＸ|文字文字|示意文字|範例文字|標題文字|請輸入文字|這裡放|待補|待確認|測試文字|test test/i;
  const IMG_PLACEHOLDER = /placeholder|placehold\.|dummyimage|via\.placeholder|picsum|lorempixel|no[-_]?image|noimage|sample\.(jpg|png)|default[-_]?img/i;

  const out = {vw, docW: document.documentElement.scrollWidth, docH: document.documentElement.scrollHeight,
               overflowX: [], clipped: [], overlap: [], brokenImg: [], foreign: [], distorted: [], smallText: [], emptyLinks: [],
               placeholder: [], emptyEls: [], edgeText: [], fontsFailed: [], images: [], bgImages: [], sections: []};

  // 1. 橫向溢出
  if (out.docW > vw + 1) {
    for (const el of document.body.querySelectorAll('*')) {
      if (!shown(el)) continue;
      const c = clipRect(el);
      if (c.right - c.left <= 0) continue;
      if (c.right > vw + 1 || c.left < -1) {
        if (el.parentElement && out.overflowX.some(o => o._el === el.parentElement)) continue;
        out.overflowX.push({_el: el, sel: path(el), box: box(el.getBoundingClientRect()), right: Math.round(c.right), text: (el.innerText || '').trim().slice(0, 60)});
        if (out.overflowX.length >= 15) break;
      }
    }
    out.overflowX.forEach(o => delete o._el);
  }

  // 2. 文字：被切、字太小、別的語系、佔位文字、手機貼邊
  const textEls = new Map();
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (tw.nextNode()) {
    const n = tw.currentNode;
    const t = n.nodeValue.replace(/\s+/g, ' ').trim();
    if (!t) continue;
    const el = n.parentElement;
    if (!el || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|OPTION)$/.test(el.tagName)) continue;
    if (!shown(el)) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const r = range.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const cur = textEls.get(el);
    if (cur) { cur.text += ' ' + t; cur.r = {left: Math.min(cur.r.left, r.left), top: Math.min(cur.r.top, r.top), right: Math.max(cur.r.right, r.right), bottom: Math.max(cur.r.bottom, r.bottom)}; }
    else textEls.set(el, {text: t, r: {left: r.left, top: r.top, right: r.right, bottom: r.bottom}});
  }
  const items = [];
  for (const [el, v] of textEls) {
    const r = v.r, c = clipRect(el);
    const s = getComputedStyle(el);
    const fs = parseFloat(s.fontSize);
    const visW = Math.min(r.right, c.right) - Math.max(r.left, c.left);
    const visH = Math.min(r.bottom, c.bottom) - Math.max(r.top, c.top);
    const fullW = r.right - r.left, fullH = r.bottom - r.top;
    const rec = {sel: path(el), text: v.text.slice(0, 160), box: {x: Math.round(r.left + sx), y: Math.round(r.top + sy), w: Math.round(fullW), h: Math.round(fullH)}, fs};
    if (visW > 0 && visH > 0) {
      const cutX = fullW - visW, cutY = fullH - visH;
      const ell = s.textOverflow === 'ellipsis' || (s.webkitLineClamp && s.webkitLineClamp !== 'none');
      const selfCut = (el.scrollWidth > el.clientWidth + 1 && s.overflowX !== 'visible') || (el.scrollHeight > el.clientHeight + 2 && s.overflowY !== 'visible');
      if (cutX > 2 || cutY > 2 || (selfCut && el.clientWidth > 0)) {
        out.clipped.push({...rec, cutX: Math.round(cutX), cutY: Math.round(cutY), ellipsis: !!ell, selfCut});
      }
      items.push({el, r: {left: Math.max(r.left, c.left), top: Math.max(r.top, c.top), right: Math.min(r.right, c.right), bottom: Math.min(r.bottom, c.bottom)}, rec});
      if (fs < opt.minFont) out.smallText.push(rec);
      if (foreignTest(v.text)) out.foreign.push({...rec, chars: foreignChars(v.text)});
      if (PLACEHOLDER.test(v.text)) out.placeholder.push({...rec, kind: 'text'});
      if (opt.mobile && !fixedish(el) && fullW < vw * 0.98 && (r.left < 8 || r.right > vw - 8) && v.text.length > 3) out.edgeText.push({...rec, left: Math.round(r.left), right: Math.round(vw - r.right)});
    }
  }
  // 3. 文字互相重疊
  for (let i = 0; i < items.length && out.overlap.length < 30; i++) {
    for (let j = i + 1; j < items.length; j++) {
      const a = items[i], b = items[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
      const h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
      if (w <= 2 || h <= 2) continue;
      const area = w * h;
      const sa = (a.r.right - a.r.left) * (a.r.bottom - a.r.top), sb = (b.r.right - b.r.left) * (b.r.bottom - b.r.top);
      if (area / Math.min(sa, sb) < 0.2) continue;
      if (fixedish(a.el) !== fixedish(b.el)) continue;
      out.overlap.push({a: a.rec, b: b.rec, ratio: +(area / Math.min(sa, sb)).toFixed(2)});
      if (out.overlap.length >= 30) break;
    }
  }
  // 4. 圖片：破圖、變形、佔位圖、清單
  const dpr = window.devicePixelRatio || 1;
  for (const img of document.images) {
    const src = img.currentSrc || img.src || '';
    const r = img.getBoundingClientRect();
    if (!shown(img)) continue;
    if (!src || src === location.href || /#$/.test(src)) { out.emptyEls.push({kind: 'img-no-src', sel: path(img), box: box(r), text: img.alt || ''}); continue; }
    if (img.complete && img.naturalWidth === 0) { out.brokenImg.push({src, sel: path(img), box: box(r), alt: img.alt}); continue; }
    if (IMG_PLACEHOLDER.test(src) || IMG_PLACEHOLDER.test(img.alt || '')) out.placeholder.push({kind: 'img', sel: path(img), box: box(r), text: src});
    const s = getComputedStyle(img);
    if (img.naturalWidth && r.width > 40 && r.height > 40 && (s.objectFit === 'fill' || !s.objectFit)) {
      const nat = img.naturalWidth / img.naturalHeight, dis = r.width / r.height;
      if (Math.abs(nat - dis) / nat > 0.06) out.distorted.push({src, sel: path(img), box: box(r), natural: +nat.toFixed(3), shown: +dis.toFixed(3)});
    }
    if (foreignTest(img.alt || '')) out.foreign.push({sel: path(img), text: 'alt=' + img.alt, box: box(r), attr: 'alt', chars: foreignChars(img.alt || '')});
    if (r.width >= 24 && r.height >= 24) out.images.push({src, alt: img.alt || '', sel: path(img), box: box(r), nw: img.naturalWidth, nh: img.naturalHeight, dpr, fit: s.objectFit});
  }
  // 背景圖（橫幅常用）
  for (const el of document.body.querySelectorAll('*')) {
    const bg = getComputedStyle(el).backgroundImage;
    if (!bg || bg === 'none' || !bg.includes('url(')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 80 || r.height < 60 || !shown(el)) continue;
    const m = [...bg.matchAll(/url\(["']?([^"')]+)["']?\)/g)].map(x => x[1]).filter(u => !u.startsWith('data:') && !u.startsWith('#') && !u.includes('%23'));
    for (const u of m) out.bgImages.push({src: new URL(u, location.href).href, sel: path(el), box: box(r), dpr, size: getComputedStyle(el).backgroundSize});
    if (out.bgImages.length > 80) break;
  }
  // 5. 屬性中的其他語系文字
  for (const el of document.querySelectorAll('[placeholder],[title],[aria-label],input[type=submit],input[type=button]')) {
    for (const k of ['placeholder', 'title', 'aria-label', 'value']) {
      const v = el.getAttribute(k);
      if (v && foreignTest(v) && shown(el)) out.foreign.push({sel: path(el), text: k + '=' + v, box: box(el.getBoundingClientRect()), attr: k, chars: foreignChars(v)});
    }
  }
  // 6. 連結與按鈕：空連結、沒有文字也沒有說明（掉字）
  for (const a of document.querySelectorAll('a[href]')) {
    if (!shown(a)) continue;
    const h = a.getAttribute('href');
    if (h === '#' || h === '' || /^javascript:/.test(h)) out.emptyLinks.push({sel: path(a), text: (a.innerText || '').trim().slice(0, 60), href: h, box: box(a.getBoundingClientRect())});
  }
  for (const el of document.querySelectorAll('h1,h2,h3,h4,h5,h6,button,a[href],[role=button],li,td,th,label,p')) {
    if (!shown(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) continue;
    const t = (el.innerText || '').trim();
    const named = el.getAttribute('aria-label') || el.getAttribute('title') || el.querySelector('img[alt]:not([alt=""]),svg,i,[class*=icon],img');
    if (!t && !named && /^(H\d|BUTTON|A)$/.test(el.tagName) && getComputedStyle(el).backgroundImage === 'none') {
      out.emptyEls.push({kind: el.tagName.toLowerCase() + '-empty', sel: path(el), box: box(r), text: el.getAttribute('href') || ''});
    }
    if (out.emptyEls.length > 40) break;
  }
  // 7. 字型載入失敗
  try { document.fonts.forEach(f => { if (f.status === 'error') out.fontsFailed.push(f.family + ' ' + f.weight + ' ' + f.style); }); } catch (e) {}
  // 8. 區塊間距：頁面主要區塊的上下內容距離
  const root = document.querySelector('main') || document.body;
  let blocks = [...root.children].filter(e => shown(e) && e.getBoundingClientRect().height > 40 && !fixedish(e));
  if (blocks.length < 3) { const inner = blocks.find(b => b.children.length >= 3); if (inner) blocks = [...inner.children].filter(e => shown(e) && e.getBoundingClientRect().height > 40); }
  const contentBounds = el => {
    let top = Infinity, bottom = -Infinity;
    for (const x of el.querySelectorAll('h1,h2,h3,h4,h5,h6,p,li,img,a,button,span,svg,video,iframe,input,picture')) {
      if (!shown(x)) continue; const r = x.getBoundingClientRect(); if (r.height < 4) continue;
      top = Math.min(top, r.top); bottom = Math.max(bottom, r.bottom);
    }
    return top === Infinity ? null : {top: top + sy, bottom: bottom + sy};
  };
  let prev = null;
  for (const b of blocks.slice(0, 40)) {
    const r = b.getBoundingClientRect(), cb = contentBounds(b);
    const rec = {sel: path(b), y: Math.round(r.top + sy), h: Math.round(r.height), contentTop: cb && Math.round(cb.top), contentBottom: cb && Math.round(cb.bottom),
                 pt: getComputedStyle(b).paddingTop, pb: getComputedStyle(b).paddingBottom, firstText: (b.innerText || '').trim().slice(0, 40)};
    if (prev && prev.contentBottom != null && rec.contentTop != null) rec.gapAbove = rec.contentTop - prev.contentBottom;
    out.sections.push(rec); prev = rec;
  }
  // 9. 頁面資訊
  out.meta = {title: document.title, lang: document.documentElement.lang,
              description: (document.querySelector('meta[name=description]') || {}).content || '',
              ogTitle: (document.querySelector('meta[property="og:title"]') || {}).content || '',
              ogImage: (document.querySelector('meta[property="og:image"]') || {}).content || '',
              h1: [...document.querySelectorAll('h1')].map(h => h.innerText.trim()).slice(0, 5)};
  return out;
}
"""

BLOB_JS = r"""
async (srcs) => {
  const out = {};
  for (const s of srcs) {
    try {
      const b = await (await fetch(s)).blob();
      out[s] = await new Promise(res => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(b); });
    } catch (e) {}
  }
  return out;
}
"""

STRUCT_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden'; };
  const t = el => (el.innerText || '').replace(/\s+/g, ' ').trim();
  const hidden = [];
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (tw.nextNode()) { const n = tw.currentNode; const v = n.nodeValue.replace(/\s+/g, ' ').trim(); const el = n.parentElement;
    if (!v || !el || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(el.tagName)) continue; if (!vis(el)) hidden.push(v); if (hidden.length > 3000) break; }
  return {
    title: document.title,
    description: (document.querySelector('meta[name=description]') || {}).content || '',
    headings: [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(h => ({tag: h.tagName, text: t(h)})).filter(h => h.text),
    buttons: [...document.querySelectorAll('button,[role=button],input[type=submit],input[type=button],a.btn,a[class*=button],a[class*=btn]')].filter(vis).map(b => t(b) || b.value || b.getAttribute('aria-label') || '').filter(Boolean),
    links: [...document.querySelectorAll('a[href]')].filter(vis).map(a => ({text: t(a).slice(0, 80) || a.getAttribute('aria-label') || (a.querySelector('img') || {}).alt || '', href: a.href, raw: a.getAttribute('href'), target: a.target})),
    alts: [...document.images].filter(vis).map(i => ({alt: i.alt, src: i.currentSrc || i.src})),
    forms: [...document.querySelectorAll('input,textarea,select')].filter(vis).map(f => ({name: f.name, type: f.type, placeholder: f.placeholder || '', label: (f.labels && f.labels[0] ? t(f.labels[0]) : '')})),
    hiddenText: hidden,
  };
}
"""


def save_blobs(proj, data):
    """程式產生的暫存圖片網址（blob:）只在當下頁面有效，掃描時直接存檔，檔名規則與 images.py 一致。"""
    import base64, hashlib
    d = proj / "data" / "images" / "files"
    d.mkdir(parents=True, exist_ok=True)
    for src, url in data.items():
        if url and "," in url:
            (d / f"{hashlib.sha1(src.encode()).hexdigest()[:16]}.img").write_bytes(base64.b64decode(url.split(",", 1)[1]))


def blank_bands(jpg, css_scale, vh):
    """整頁截圖中，大片同一顏色的橫帶（可能是圖片沒出來、區塊空白）。"""
    try:
        from PIL import Image, ImageStat
    except ImportError:
        return []
    im = Image.open(jpg).convert("L")
    w, h = im.size
    small = im.resize((max(1, w // 8), max(1, h // 8)))
    sw, sh = small.size
    bands, start = [], None
    for y in range(sh):
        row = small.crop((0, y, sw, y + 1))
        flat = ImageStat.Stat(row).stddev[0] < 2.5
        if flat and start is None:
            start = y
        if (not flat or y == sh - 1) and start is not None:
            hh = (y - start) * 8 / css_scale
            if hh >= max(450, vh * 0.6):
                bands.append({"y": round(start * 8 / css_scale), "h": round(hh)})
            start = None
    return bands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("proj")
    ap.add_argument("--vp", default="")
    ap.add_argument("--pages", default="")
    a = ap.parse_args()
    proj = project(a.proj)
    cfg = load_site(proj)
    main_vp, mob_vp = cfg["main_viewport"], cfg["mobile_viewport"]
    if a.vp or a.pages:
        vps = a.vp.split(",") if a.vp else cfg["viewports"]
        plan = {vp: load_pages(proj, a.pages or "all") for vp in vps}
    else:
        allp, reps = load_pages(proj, "all"), load_pages(proj, "reps")
        plan = {vp: (allp if vp in (main_vp, mob_vp) else reps) for vp in cfg["viewports"]}
    opt = {"foreign": cfg["lang"]["foreign"], "hans": HANS_ONLY, "minFont": cfg["min_font_px"]}
    with sync_playwright() as p:
        b = launch(p, cfg)
        for vp, pages in plan.items():
            ctx = new_context(b, cfg, vp)
            page = ctx.new_page()
            console, failed, http = [], [], []
            page.on("console", lambda m: console.append({"type": m.type, "text": m.text[:400]}) if m.type == "error" else None)
            page.on("pageerror", lambda e: console.append({"type": "pageerror", "text": str(e)[:400]}))
            page.on("requestfailed", lambda r: failed.append({"url": r.url, "failure": str(r.failure)[:200], "type": r.resource_type}))
            page.on("response", lambda r: http.append({"url": r.url, "status": r.status, "type": r.request.resource_type}) if r.status >= 400 else None)
            for pg in pages:
                u, s = pg["url"], pg["slug"]
                console.clear(); failed.clear(); http.clear()
                res = {"url": u, "viewport": vp, "slug": s, "dpr": VIEWPORTS[vp].get("device_scale_factor", 1)}
                tm, t0 = {}, time.time()
                try:
                    r = page.goto(u, wait_until="load", timeout=60000)
                    tm["load"] = time.time() - t0
                    res["status"] = r.status if r else None
                    page.wait_for_timeout(cfg["wait_ms"])
                    res["dismissed"] = dismiss(page, cfg)
                    settle(page)
                    res["dismissed"] += [x for x in dismiss(page, cfg, wait=False) if x not in res["dismissed"]]
                    tm["settle"] = time.time() - t0 - sum(tm.values())
                    res["checks"] = page.evaluate(CHECK_JS, {**opt, "mobile": vp.startswith("m")})
                    tm["check"] = time.time() - t0 - sum(tm.values())
                    blobs = sorted({i["src"] for i in res["checks"]["images"] + res["checks"]["bgImages"] if i["src"].startswith("blob:")})
                    if blobs:
                        save_blobs(proj, page.evaluate(BLOB_JS, blobs[:60]))
                    d = proj / "evidence" / "pages" / s
                    d.mkdir(parents=True, exist_ok=True)
                    shot = d / f"{vp}_full.jpg"
                    doc_h = page.evaluate("document.documentElement.scrollHeight")
                    if doc_h * res["dpr"] > 16000:
                        res["shot_dpr"] = 1
                        page.screenshot(path=str(shot), full_page=True, type="jpeg", quality=80, scale="css")
                    else:
                        page.screenshot(path=str(shot), full_page=True, type="jpeg", quality=80)
                    tm["shot"] = time.time() - t0 - sum(tm.values())
                    res["checks"]["blankBands"] = blank_bands(shot, res.get("shot_dpr", res["dpr"]), page.viewport_size["height"])
                    if vp == main_vp:
                        (proj / "data" / "text").mkdir(parents=True, exist_ok=True)
                        (proj / "data" / "text" / f"{s}.txt").write_text(page.evaluate("document.body.innerText"), encoding="utf-8")
                        st = page.evaluate(STRUCT_JS)
                        st["url"] = u
                        # 頁籤、輪播、收合裡還沒打開的內容：畫面文字抓不到，另外存一份給文案檢查與詞表比對
                        (proj / "data" / "text" / f"{s}__hidden.txt").write_text("\n".join(dict.fromkeys(st["hiddenText"])), encoding="utf-8")
                        wjson(proj / "data" / "struct" / f"{s}.json", st)
                except Exception as e:
                    res["error"] = str(e).splitlines()[0][:300]
                res["console"], res["failed"], res["http"] = list(console), list(failed), list(http)
                wjson(proj / "data" / "auto" / vp / f"{s}.json", res)
                c = res.get("checks", {})
                print(vp, s, res.get("status"), "ovf", len(c.get("overflowX", [])), "clip", len(c.get("clipped", [])), "ovl", len(c.get("overlap", [])),
                      "foreign", len(c.get("foreign", [])), "broken", len(c.get("brokenImg", [])), "ph", len(c.get("placeholder", [])), " ".join(f"{k}{v:.0f}s" for k, v in tm.items()), res.get("error", ""), flush=True)
            ctx.close()
        b.close()


if __name__ == "__main__":
    main()
