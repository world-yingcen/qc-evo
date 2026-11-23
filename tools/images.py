# -*- coding: utf-8 -*-
"""圖片盤點：下載全站用到的圖片（去重）、量解析度與清晰度、用 macOS 內建文字辨識讀出圖上文字。

  images.py <專案> [--no-ocr]
先跑 scan.py。輸出：
  data/images.json                 每張圖一筆：網址、尺寸、用在哪幾頁、解析度是否撐得起顯示尺寸、清晰度、圖上文字
  data/images/files/               原圖
  data/images/view/<編號>.jpg       有文字的圖，縮成適合 AI 檢視的大小
  data/images/textcrop/<編號>.jpg   有文字的圖，只取文字範圍並放大（看筆畫、拼字用）
  data/images/sheet_<n>.jpg        沒有文字的大圖縮圖總表（每張 12 格，看明顯的合成瑕疵用）
"""
import argparse, hashlib, json, os, subprocess, sys, tempfile, urllib.request
from urllib.parse import urljoin
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, rjson, wjson, TOOLS
from PIL import Image, ImageDraw, ImageFilter, ImageStat, ImageOps

Image.MAX_IMAGE_PIXELS = 200_000_000
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
OCR_BIN = Path.home() / ".local/share/site-audit/ocr"


def collect(proj, cfg):
    imgs = {}
    for f in sorted((proj / "data" / "auto").glob("*/*.json")):
        d = rjson(f)
        c = d.get("checks") or {}
        for kind, arr in (("img", c.get("images", [])), ("bg", c.get("bgImages", []))):
            for it in arr:
                src = it["src"]
                if src.startswith("data:") or "%23" in src or "#" in src:
                    continue
                e = imgs.setdefault(src, {"src": src, "usages": [], "alts": set()})
                e["usages"].append({"slug": d["slug"], "vp": d["viewport"], "kind": kind, "sel": it["sel"], "box": it["box"],
                                    "dpr": it.get("dpr", 1), "fit": it.get("fit") or it.get("size") or ""})
                if it.get("alt"):
                    e["alts"].add(it["alt"])
        og = (c.get("meta") or {}).get("ogImage")
        if og:
            og = urljoin(d["url"], og)
            e = imgs.setdefault(og, {"src": og, "usages": [], "alts": set()})
            e["usages"].append({"slug": d["slug"], "vp": d["viewport"], "kind": "og", "sel": "meta og:image", "box": None, "dpr": 1, "fit": ""})
    return imgs


def download(src, dest_dir):
    h = hashlib.sha1(src.encode()).hexdigest()[:16]
    ext = os.path.splitext(src.split("?")[0])[1].lower()[:6] or ".img"
    p = dest_dir / f"{h}{ext}"
    if (dest_dir / f"{h}.img").exists():
        return dest_dir / f"{h}.img", None
    if p.exists() and p.stat().st_size:
        return p, None
    if src.startswith("blob:"):
        return None, "暫存圖片網址（blob），掃描時沒有存到"
    try:
        req = urllib.request.Request(src, headers={"User-Agent": UA, "Referer": src})
        with urllib.request.urlopen(req, timeout=40) as r:
            data = r.read(30_000_000)
        p.write_bytes(data)
        return p, None
    except Exception as e:
        return None, str(e)[:200]


def browser_fetch(cfg, imgs, dest_dir):
    """Python 下載會因憑證檢查失敗的圖片（例如主機名稱含底線），改由瀏覽器在網站頁面內讀取，走瀏覽器自己的安全檢查。"""
    need = []
    for src in imgs:
        if src.startswith("blob:"):
            continue
        h = hashlib.sha1(src.encode()).hexdigest()[:16]
        if (dest_dir / f"{h}.img").exists():
            continue
        try:
            urllib.request.urlopen(urllib.request.Request(src, method="HEAD", headers={"User-Agent": UA}), timeout=15).close()
        except urllib.error.URLError as e:
            if "CERTIFICATE_VERIFY_FAILED" in str(e):
                need.append(src)
        except Exception:
            pass
    if not need:
        return
    import base64
    from playwright.sync_api import sync_playwright
    from common import launch, new_context
    js = """async (srcs) => { const out = {}; for (const s of srcs) { try { const b = await (await fetch(s)).blob();
        out[s] = await new Promise(res => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(b); }); } catch (e) {} } return out; }"""
    with sync_playwright() as p:
        b = launch(p, cfg)
        page = new_context(b, cfg, cfg["main_viewport"]).new_page()
        page.goto(cfg["start_url"], wait_until="domcontentloaded", timeout=60000)
        got = page.evaluate(js, need)
        b.close()
    for src, url in got.items():
        if url and "," in url:
            (dest_dir / f"{hashlib.sha1(src.encode()).hexdigest()[:16]}.img").write_bytes(base64.b64decode(url.split(",", 1)[1]))
    print(f"由瀏覽器補下載 {len(got)} / {len(need)} 張", flush=True)


def ratio(u, iw, ih):
    """原圖像素 ÷ 螢幕實際需要的像素；小於 1 代表被放大顯示、會變糊。"""
    b = u.get("box")
    if not b or not b["w"] or not b["h"]:
        return None
    need_w, need_h = b["w"] * u["dpr"], b["h"] * u["dpr"]
    fit = u.get("fit") or ""
    if "cover" in fit:
        scale = max(need_w / iw, need_h / ih)
    elif "contain" in fit:
        scale = min(need_w / iw, need_h / ih)
    else:
        scale = need_w / iw
    return round(1 / scale, 2) if scale else None


def sharpness(im):
    g = im.convert("L")
    g.thumbnail((900, 900))
    lap = g.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
    return round(ImageStat.Stat(lap).stddev[0], 2)


def run_ocr(files, langs):
    if not files:
        return {}
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as t:
        t.write("\n".join(str(f) for f in files))
        lst = t.name
    cmd = [str(OCR_BIN), ",".join(langs), lst] if OCR_BIN.exists() else ["swift", str(TOOLS / "ocr.swift"), ",".join(langs), lst]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=1800).stdout
    except Exception as e:
        print("文字辨識失敗：", e)
        return {}
    res = {}
    for line in out.splitlines():
        try:
            d = json.loads(line)
            res[d["file"]] = d
        except Exception:
            pass
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("proj")
    ap.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args()
    proj = project(a.proj)
    cfg = load_site(proj)
    base = proj / "data" / "images"
    for d in ("files", "view", "textcrop"):
        (base / d).mkdir(parents=True, exist_ok=True)
    imgs = collect(proj, cfg)
    print("不重複圖片", len(imgs), flush=True)
    browser_fetch(cfg, imgs, base / "files")
    rows, ocr_targets, by_content = [], [], {}
    for i, (src, e) in enumerate(sorted(imgs.items(), key=lambda kv: -len(kv[1]["usages"]))):
        row = {"id": f"img{i + 1:03d}", "src": src, "alts": sorted(e["alts"]), "pages": sorted({u["slug"] for u in e["usages"]}),
               "usage_count": len(e["usages"])}
        f, err = download(src, base / "files")
        if err:
            row["error"] = err
            rows.append(row)
            continue
        digest = hashlib.sha1(f.read_bytes()).hexdigest()
        if digest in by_content:
            first = by_content[digest]
            first["pages"] = sorted(set(first["pages"]) | set(row["pages"]))
            first["usage_count"] += row["usage_count"]
            first["alts"] = sorted(set(first["alts"]) | set(row["alts"]))
            first["same_image_urls"] = first.get("same_image_urls", []) + [src]
            continue
        by_content[digest] = row
        row["file"] = str(f.relative_to(proj))
        if f.suffix == ".svg" or f.read_bytes()[:5] in (b"<?xml", b"<svg "):
            row["format"] = "svg"
            rows.append(row)
            continue
        try:
            im = Image.open(f)
            im.load()
            row["format"], (row["w"], row["h"]) = im.format, im.size
            if im.mode in ("P", "LA", "RGBA"):
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[-1])
                im = bg
            else:
                im = im.convert("RGB")
        except Exception as ex:
            row["error"] = "無法開啟：" + str(ex)[:120]
            rows.append(row)
            continue
        worst = None
        for u in e["usages"]:
            r = ratio(u, row["w"], row["h"])
            if r is not None and u["box"]["w"] >= 160 and (worst is None or r < worst[0]):
                worst = (r, u)
        if worst:
            row["worst_ratio"], row["worst_usage"] = worst[0], worst[1]
        row["sharp"] = sharpness(im)
        row["_im"] = im
        if min(row["w"], row["h"]) >= 40:
            ocr_targets.append(f)
        rows.append(row)
        if (i + 1) % 25 == 0:
            print("已處理", i + 1, flush=True)

    ocr = {} if a.no_ocr else run_ocr(ocr_targets, cfg["lang"]["ocr"])
    no_text = []
    for row in rows:
        im = row.pop("_im", None)
        if im is None:
            continue
        o = ocr.get(str(proj / row["file"])) if row.get("file") else None
        lines = [l for l in (o or {}).get("lines", []) if l["conf"] >= 0.3]
        row["ocr_lines"] = lines
        row["ocr_text"] = "\n".join(l["text"] for l in lines)
        row["has_text"] = sum(ch.isalnum() for ch in row["ocr_text"]) >= 3
        if row["has_text"]:
            v = im.copy()
            v.thumbnail((1600, 1600))
            v.save(base / "view" / f"{row['id']}.jpg", quality=85)
            row["view"] = f"data/images/view/{row['id']}.jpg"
            x0 = min(l["box"][0] for l in lines); y0 = min(l["box"][1] for l in lines)
            x1 = max(l["box"][0] + l["box"][2] for l in lines); y1 = max(l["box"][1] + l["box"][3] for l in lines)
            pad = int(max(x1 - x0, y1 - y0) * 0.06) + 8
            crop = im.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))
            minh = min(l["box"][3] for l in lines) or 1
            scale = min(3.0, max(1.0, 40 / minh), 2400 / max(crop.width, 1))
            if scale != 1:
                crop = crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale))), Image.LANCZOS)
            crop.save(base / "textcrop" / f"{row['id']}.jpg", quality=90)
            row["textcrop"] = f"data/images/textcrop/{row['id']}.jpg"
        else:
            v = im.copy()
            v.thumbnail((1600, 1600))
            v.save(base / "view" / f"{row['id']}.jpg", quality=85)
            row["view"] = f"data/images/view/{row['id']}.jpg"
            if row["w"] >= 300 and row["h"] >= 200:
                no_text.append((row["id"], im))
    # 沒有文字的大圖：縮圖總表
    sheets = []
    for k in range(0, len(no_text), 12):
        chunk = no_text[k:k + 12]
        cell_w, cell_h = 480, 360
        sheet = Image.new("RGB", (cell_w * 4, (cell_h + 28) * 3), (40, 40, 40))
        dr = ImageDraw.Draw(sheet)
        for j, (iid, im) in enumerate(chunk):
            t = ImageOps.contain(im, (cell_w - 8, cell_h - 8))
            cx, cy = (j % 4) * cell_w, (j // 4) * (cell_h + 28)
            sheet.paste(t, (cx + 4, cy + 4))
            dr.rectangle((cx, cy + cell_h, cx + cell_w, cy + cell_h + 28), fill=(0, 0, 0))
            dr.text((cx + 8, cy + cell_h + 8), iid, fill=(255, 255, 0))
        p = base / f"sheet_{k // 12 + 1}.jpg"
        sheet.save(p, quality=85)
        sheets.append({"file": f"data/images/{p.name}", "ids": [x[0] for x in chunk]})
    wjson(proj / "data" / "images.json", {"ocr_engine": "macOS Vision" if ocr else "未執行", "languages": cfg["lang"]["ocr"],
                                           "images": rows, "sheets": sheets})
    print(f"完成：{len(rows)} 張，有文字 {sum(1 for r in rows if r.get('has_text'))} 張，縮圖總表 {len(sheets)} 張，"
          f"解析度不足 {sum(1 for r in rows if r.get('worst_ratio', 9) < 0.75)} 張，下載失敗 {sum(1 for r in rows if r.get('error'))} 張")


if __name__ == "__main__":
    main()
