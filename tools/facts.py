# -*- coding: utf-8 -*-
"""資料比對（不連網站，只讀 scan.py 與 images.py 的結果）。

  facts.py <專案>
做四件事，輸出 data/facts.json：
  1. 從每頁文字、電話與信箱連結、圖片上的文字，抽出電話、Email、LINE、地址、營業時間、統一編號、價格寫法
  2. 和「對照資料.csv」逐筆比對；也反過來檢查對照資料本身（網站多數頁面寫法一致、只有對照資料不同時，標成「對照資料可能有誤」）
  3. 圖片上的聯絡資訊，和網站文字、對照資料比對
  4. 用詞一致性：品牌詞表的錯誤寫法與近似拼法、同一個詞的多種寫法（大小寫、連字號、空格、台／臺、全形半形）
所有結果都是「候選」，由資料核對員與文案檢查員判讀後才會進報告。
"""
import re, sys, unicodedata
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, rjson, wjson, read_csv

PHONE = re.compile(r"(?<![\w/.])(?:\+\s?\d{1,3}[\s\-]?\(?0?\d{1,3}\)?|\(0\d{1,3}\)|0\d{1,3})[\s\-]?\d{3,4}[\s\-]?\d{3,4}(?:\s?(?:#|ext\.?|分機)\s?\d{1,5})?(?![\w/])")
EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
LINE_ID = re.compile(r"(?:LINE|Line|line)\s*(?:ID|Id|id|官方帳號|帳號)?\s*[:：]?\s*(@[\w.\-]{2,30})")
HOURS = re.compile(r"\d{1,2}[:：]\d{2}\s*(?:[-~–～—]|至|到|to)\s*\d{1,2}[:：]\d{2}")
TAXID = re.compile(r"(?:統一編號|統編|Tax ID|VAT)[^\d]{0,4}(\d{8})")
ADDR_ZH = re.compile(r"(?:\d{3,6}\s?)?[一-鿿]{1,3}[市縣][一-鿿]{1,4}[區鄉鎮市][^\s，,。；;、（(]{2,40}?號(?:之\s?\d+)?(?:\s?\d+\s?[樓F](?:之\s?\d+)?)?")
ADDR_EN = re.compile(r"No\.\s?\d+[^\n]{4,140}?(?:Taiwan(?:\s?\(R\.O\.C\.\))?|R\.O\.C\.?|City|County|District|Dist\.)(?:[ ,]+\d{3,6})?", re.I)
PRICE = re.compile(r"(?:NT\s?\$|NTD|TWD|US\$|\$|＄|NT)\s?\d[\d,]*(?:\.\d+)?(?:\s?元)?|\d[\d,]*\s?(?:元|圓)(?![一-鿿]{0,1}(?:起))?")


def nfkc(s):
    return unicodedata.normalize("NFKC", s)


def norm_phone(s):
    s = re.split(r"#|ext|分機", s)[0]
    d = re.sub(r"\D", "", s)
    if d.startswith("886"):
        d = "0" + d[3:].lstrip("0")
    return d


def norm_addr(s):
    s = nfkc(s).replace("臺", "台").lower()
    s = re.sub(r"^\d{3,6}", "", s.strip())
    return re.sub(r"[\s,.\-()（）]", "", s)


def norm_hours(s):
    s = nfkc(s)
    return re.sub(r"\s*(?:[-~–～—]|至|到|to)\s*", "-", re.sub(r"\s+", "", s.replace("：", ":")))


def lev(a, b, cap=4):
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def plural(a, b):
    """單複數或所有格不同（Wizard／Wizards／Wizard's）不算拼錯。"""
    a, b = a.replace("’", "'"), b.replace("’", "'")
    return any(x == y + suf for x, y in ((a, b), (b, a)) for suf in ("s", "es", "'s", "s'"))


def price_sig(s):
    s = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: "9,999" if "," in m.group() else "9999", s)
    return s


CAT_ALIASES = {"電話": "phone", "phone": "phone", "手機": "phone", "傳真": "phone", "email": "email", "e-mail": "email", "信箱": "email",
               "地址": "address", "address": "address", "營業時間": "hours", "時間": "hours", "line": "line", "統一編號": "taxid", "統編": "taxid",
               "價格": "price", "售價": "price"}


def extract(text):
    t = nfkc(text)
    out = defaultdict(list)
    for m in PHONE.finditer(t):
        raw = m.group().strip()
        d = norm_phone(raw)
        if 8 <= len(d) <= 12 and d.startswith("0"):
            out["phone"].append((d, raw))
    for m in EMAIL.finditer(t):
        out["email"].append((m.group().lower(), m.group()))
    for m in LINE_ID.finditer(t):
        out["line"].append((m.group(1).lower(), m.group(1)))
    for m in HOURS.finditer(t):
        out["hours"].append((norm_hours(m.group()), m.group()))
    for m in TAXID.finditer(t):
        out["taxid"].append((m.group(1), m.group(1)))
    for rx in (ADDR_ZH, ADDR_EN):
        for m in rx.finditer(text):
            out["address"].append((norm_addr(m.group()), m.group().strip()))
    return out


def context(text, needle, width=40):
    i = text.find(needle)
    if i < 0:
        return ""
    return text[max(0, i - width): i + len(needle) + width].replace("\n", " ")


def main():
    proj = project(sys.argv[1])
    cfg = load_site(proj)
    texts = {p.stem: p.read_text(encoding="utf-8") for p in sorted((proj / "data" / "text").glob("*.txt")) if not p.stem.endswith("__hidden")}
    hidden = {p.stem[:-8]: p.read_text(encoding="utf-8") for p in sorted((proj / "data" / "text").glob("*__hidden.txt"))}
    structs = {p.stem: rjson(p) for p in sorted((proj / "data" / "struct").glob("*.json"))}
    pages_meta = {p["slug"]: p["url"] for p in (rjson(proj / "data" / "pages.json") or {}).get("pages", [])}
    imgs = (rjson(proj / "data" / "images.json") or {}).get("images", [])

    # 1. 抽出
    site = defaultdict(lambda: defaultdict(lambda: {"forms": defaultdict(set), "pages": set(), "images": set(), "links": set()}))
    for s, t in texts.items():
        st = structs.get(s) or {}
        extra = "\n".join([st.get("title", ""), st.get("description", "")] + [a.get("alt", "") for a in st.get("alts", [])])
        for cat, vals in extract(t + "\n" + extra).items():
            for k, raw in vals:
                site[cat][k]["forms"][raw].add(s)
                site[cat][k]["pages"].add(s)
    tel_mismatch = []
    for s, st in structs.items():
        for l in (st or {}).get("links", []):
            raw = l.get("raw") or ""
            if raw.lower().startswith("tel:"):
                d = norm_phone(raw[4:])
                site["phone"][d]["links"].add(s)
                shown = norm_phone(l.get("text", ""))
                if len(shown) >= 8 and shown != d:
                    tel_mismatch.append({"page": s, "link_text": l.get("text"), "href": raw})
            elif raw.lower().startswith("mailto:"):
                e = raw[7:].split("?")[0].lower()
                site["email"][e]["links"].add(s)
                if "@" in (l.get("text") or "") and l["text"].strip().lower() != e:
                    tel_mismatch.append({"page": s, "link_text": l.get("text"), "href": raw})
            elif "line.me" in raw.lower():
                m = re.search(r"(@[\w.\-]+)|ti/p/([~@%\w.\-]+)", raw)
                if m:
                    v = (m.group(1) or m.group(2)).replace("%40", "@").replace("~", "").lower()
                    site["line"][v if v.startswith("@") else "@" + v]["links"].add(s)
    img_contacts = []
    for im in imgs:
        if not im.get("has_text"):
            continue
        for cat, vals in extract(im.get("ocr_text", "")).items():
            for k, raw in vals:
                site[cat][k]["forms"][raw].add("圖片 " + im["id"])
                site[cat][k]["images"].add(im["id"])
                img_contacts.append({"image": im["id"], "category": cat, "value": raw, "key": k, "pages": im.get("pages", [])[:8]})

    def dump(cat):
        out = []
        for k, v in site[cat].items():
            out.append({"key": k, "forms": {f: sorted(p)[:15] for f, p in v["forms"].items()}, "page_count": len(v["pages"]),
                        "pages": sorted(v["pages"])[:20], "images": sorted(v["images"]), "link_pages": sorted(v["links"])[:20]})
        return sorted(out, key=lambda x: -(x["page_count"] + len(x["images"]) + len(x["link_pages"])))

    contacts = {c: dump(c) for c in ("phone", "email", "line", "address", "hours", "taxid")}

    # 2. 對照資料比對與自我複檢
    ref_rows = read_csv(proj / cfg.get("reference_csv", "對照資料.csv"))
    ref_check = []
    ref_keys = defaultdict(set)
    all_text = "\n".join(texts.values()) + "\n" + "\n".join(im.get("ocr_text", "") for im in imgs)
    all_norm = nfkc(all_text)
    for r in ref_rows:
        cat_raw = r.get("類別", "")
        cat = CAT_ALIASES.get(cat_raw.lower(), CAT_ALIASES.get(cat_raw, "other"))
        val = r.get("內容", "")
        rec = {"category": cat_raw, "item": r.get("項目", ""), "value": val, "source": r.get("資料來源", ""), "note": r.get("備註", "")}
        if cat == "phone":
            k = norm_phone(val)
            rec["format_ok"] = 8 <= len(k) <= 12 and k.startswith("0")
        elif cat == "email":
            k = val.lower()
            rec["format_ok"] = bool(EMAIL.fullmatch(val))
        elif cat == "address":
            k = norm_addr(val)
        elif cat == "hours":
            k = norm_hours(val)
        elif cat == "line":
            k = val.lower() if val.startswith("@") else "@" + val.lower()
        else:
            k = None
        if k is not None:
            ref_keys[cat].add(k)
            exact = site[cat].get(k)
            rec["found_pages"] = sorted(exact["pages"])[:20] if exact else []
            rec["found_images"] = sorted(exact["images"]) if exact else []
            near = []
            for k2, v2 in site[cat].items():
                if k2 == k:
                    continue
                dist = lev(k, k2, 6)
                lim = 2 if cat in ("phone", "taxid") else max(2, len(k) // 6)
                if dist <= lim:
                    near.append({"value": min(v2["forms"], default=k2), "distance": dist, "link_pages": sorted(v2["links"])[:15],
                                 "pages": sorted(v2["pages"])[:15], "page_count": len(v2["pages"]), "images": sorted(v2["images"])})
            rec["near_variants"] = sorted(near, key=lambda x: -x["page_count"])
        else:
            n = nfkc(val)
            rec["found_text"] = bool(n) and n in all_norm
            if cat == "price" and not rec["found_text"]:
                digits = re.sub(r"[^\d]", "", n)
                rec["number_found"] = bool(digits) and re.search(r"(?<!\d)" + digits[:1] + r",?" + ",?".join(digits[1:]) + r"(?!\d)", all_norm) is not None
        # 判斷
        if rec.get("format_ok") is False:
            rec["status"] = "對照資料格式可疑"
        elif rec.get("found_pages") or rec.get("found_images") or rec.get("found_text"):
            rec["status"] = "網站有出現" + ("，但另有近似寫法" if rec.get("near_variants") else "")
        elif rec.get("near_variants"):
            top = rec["near_variants"][0]
            rec["status"] = "對照資料可能有誤（網站多頁一致寫法不同）" if top["page_count"] >= 3 else "網站寫法不同"
        else:
            rec["status"] = "網站沒有出現"
        ref_check.append(rec)
    # 對照資料內同一項目給了不同值
    seen_items = defaultdict(set)
    for r in ref_rows:
        seen_items[(r.get("類別"), r.get("項目"))].add(r.get("內容"))
    ref_conflicts = [{"category": c, "item": i, "values": sorted(v)} for (c, i), v in seen_items.items() if len(v) > 1]
    # 網站有、對照資料沒有
    site_only = []
    if ref_rows:
        for cat in ("phone", "email", "line", "address", "taxid"):
            for it in contacts[cat]:
                if it["key"] not in ref_keys[cat]:
                    site_only.append({"category": cat, **it})
    for ic in img_contacts:
        ks = {x["key"]: x for x in contacts[ic["category"]]}
        ic["also_in_page_text"] = bool(ks.get(ic["key"]) and ks[ic["key"]]["page_count"])
        ic["in_reference"] = ic["key"] in ref_keys[ic["category"]] if ref_rows else None
        ic["nearest_site_value"] = min(((lev(ic["key"], k, 6), k) for k, v in ks.items() if k != ic["key"] and v["page_count"]), default=(None, None))

    # 3. 用詞：品牌詞表
    glossary_path = proj / cfg.get("glossary_csv", "品牌詞表.csv")
    if not glossary_path.is_file():
        sys.exit(f"找不到品牌詞表：{glossary_path}，請檢查 site.json 的 glossary_csv。")
    glossary = read_csv(glossary_path)
    print(f"品牌詞表：{glossary_path.name}，{len(glossary)} 筆")
    sources = dict(texts)
    for s, st in structs.items():
        sources[s] = sources.get(s, "") + "\n" + (st or {}).get("title", "") + "\n" + (st or {}).get("description", "")
    for s, st in structs.items():
        h = hidden.get(s) or "\n".join((st or {}).get("hiddenText", []))
        if h:
            sources[s + "（未展開的頁籤、輪播、收合內容）"] = h
    for im in imgs:
        if im.get("has_text"):
            sources["圖片 " + im["id"]] = im.get("ocr_text", "")
    glossary_hits = []
    for g in glossary:
        term = g.get("正確寫法", "")
        if not term:
            continue
        wrongs = [w.strip() for w in re.split(r"[｜|;；、]", g.get("常見錯誤寫法", "")) if w.strip()]
        # 只差大小寫、或只是正確寫法的一小段（world of）不當錯誤寫法比對，大小寫由下面的視窗比對處理
        wrongs = [w for w in wrongs if w.lower() not in term.lower()]
        hits = defaultdict(list)
        for src, t in sources.items():
            for w in wrongs:
                rx = re.compile((r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])") if re.search(r"[A-Za-z]", w) else re.escape(w))
                for m in rx.finditer(t):
                    hits[("列出的錯誤寫法", w)].append({"where": src, "context": context(t, w)})
            if re.search(r"[A-Za-z]", term):
                n = len(term.split())
                words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’&.\-]*", t)
                for i in range(len(words) - n + 1):
                    cand = " ".join(words[i:i + n]).strip(".")
                    if cand == term or cand in wrongs:
                        continue
                    if cand.lower() == term.lower():
                        hits[("大小寫不同", cand)].append({"where": src, "context": context(t, cand)})
                    elif len(term) >= 4 and not plural(cand.lower(), term.lower()) and \
                            lev(cand.lower(), term.lower(), lim := max(1, len(term) // 7)) <= lim:
                        hits[("近似拼法", cand)].append({"where": src, "context": context(t, cand)})
                    if n > 1 and cand.replace(" ", "").lower() == term.replace(" ", "").lower() and cand.lower() != term.lower():
                        hits[("空格不同", cand)].append({"where": src, "context": context(t, cand)})
                for m in re.finditer(re.escape(term.replace(" ", "")), t, re.I):
                    if " " in term and m.group() != term:
                        hits[("空格不同", m.group())].append({"where": src, "context": context(t, m.group())})
            elif len(term) >= 3:
                for i in range(len(t) - len(term) + 1):
                    cand = t[i:i + len(term)]
                    if cand != term and cand not in wrongs and sum(a != b for a, b in zip(cand, term)) == 1 and re.fullmatch(r"[一-鿿]+", cand):
                        hits[("近似寫法", cand)].append({"where": src, "context": context(t, cand)})
        for (kind, form), where in hits.items():
            glossary_hits.append({"term": term, "kind": kind, "form": form, "count": len(where), "where": where[:12]})

    # 4. 同一個詞的多種寫法（不需要詞表）
    forms = defaultdict(lambda: defaultdict(set))
    for src, t in sources.items():
        if cfg["language"] in ("zh-Hant", "zh-Hans"):
            for m in re.finditer(r"[臺台](?:北|中|南|東|灣)", t):
                forms["台/臺" + m.group()[1]][m.group()].add(src)
        clean = re.sub(r"[\w.+\-]+@[\w\-.]+|https?://\S+|www\.\S+", " ", t)
        for line in clean.splitlines():
            toks = re.findall(r"[A-Za-z][A-Za-z'’]*(?:-[A-Za-z]+)*", line)
            for i, tk in enumerate(toks):
                for cand in (tk, " ".join(toks[i:i + 2]), " ".join(toks[i:i + 3])):
                    key = re.sub(r"[^a-z]", "", cand.lower())
                    if len(key) >= 6:
                        forms[key][cand].add(src)
    variants = []
    for key, fm in forms.items():
        if len(fm) < 2:
            continue
        # 只留「空格、連字號不同」的寫法（Black List／Blacklist、Nine Hole／Nine-Hole）與台／臺；純大小寫差異多半是標題樣式，交給文案檢查員讀全文判斷
        if not key.startswith("台/臺") and len({f.lower() for f in fm}) < 2:
            continue
        variants.append({"key": key, "forms": {f: {"count": len(p), "where": sorted(p)[:8]} for f, p in fm.items()},
                         "total": sum(len(p) for p in fm.values())})
    # 長片語被短片語涵蓋時只留短的
    keys = {v["key"] for v in variants}
    variants = [v for v in variants if not any(k != v["key"] and k in v["key"] and not k.startswith("台/臺") for k in keys)]
    variants.sort(key=lambda x: -x["total"])

    # 5. 價格寫法與中文標點混用
    price_formats = defaultdict(lambda: {"count": 0, "examples": []})
    punct = []
    for src, t in sources.items():
        for m in PRICE.finditer(t):
            sig = price_sig(m.group().strip())
            pf = price_formats[sig]
            pf["count"] += 1
            if len(pf["examples"]) < 6:
                pf["examples"].append({"where": src, "text": m.group().strip(), "context": context(t, m.group(), 25)})
        if cfg["language"] in ("zh-Hant", "zh-Hans"):
            for m in re.finditer(r"[一-鿿][,;:!?()][一-鿿\s]|[一-鿿]\s?\((?=[一-鿿])", t):
                punct.append({"where": src, "text": m.group(), "context": context(t, m.group(), 20)})
    wjson(proj / "data" / "facts.json", {
        "pages": pages_meta, "contacts": contacts, "reference_rows": len(ref_rows), "reference_check": ref_check, "reference_conflicts": ref_conflicts,
        "site_only_contacts": site_only, "link_text_mismatch": tel_mismatch, "image_contacts": img_contacts,
        "glossary_rows": len(glossary), "glossary_hits": glossary_hits, "variants": variants[:200],
        "price_formats": dict(sorted(price_formats.items(), key=lambda kv: -kv[1]["count"])), "halfwidth_punct_in_cjk": punct[:200]})
    print(f"電話 {len(contacts['phone'])}、Email {len(contacts['email'])}、地址 {len(contacts['address'])}、"
          f"對照資料 {len(ref_rows)} 筆（需注意 {sum(1 for r in ref_check if not r['status'].startswith('網站有出現') or '近似' in r['status'])} 筆）、"
          f"圖片上的聯絡資訊 {len(img_contacts)} 筆、詞表命中 {len(glossary_hits)} 筆、多種寫法 {len(variants)} 組、價格寫法 {len(price_formats)} 種")


if __name__ == "__main__":
    main()
