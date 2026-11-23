# -*- coding: utf-8 -*-
"""由 issues_draft.json 產出交付給設計部的三個檔案：
  檢核報告.md     給設計師的 AI 讀（圖片用相對路徑）
  檢核報告.html   給人看（圖片內嵌，單檔可直接轉寄）
  issues.json    機器可讀版

  build_report.py <專案>
先跑 annotate.py 產生截圖。
"""
import base64, html, io, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import project, load_site, rjson, wjson, abs_url, LEVELS, LEVEL_DESC
from PIL import Image

GUIDE = ("每個問題是一個獨立區塊，欄位固定為：頁面、寬度、現況、問題、建議修正結果、修改位置、截圖。"
         "「建議修正結果」寫的是修完後應該長什麼樣，可以直接當驗收條件。截圖有兩個版本：標註版（紅框加編號，框上的說明就是問題點）"
         "與原圖（同一範圍、沒有標記）。同一批資料的機器可讀版在 `issues.json`。等級為「待業主或專案確認」的項目請先不要動，等確認後再改。")


def shot_files(proj, iid):
    d = proj / "evidence" / "issues" / iid
    if not d.exists():
        return []
    raws = sorted(p for p in d.glob(f"{iid}_*.png") if not p.stem.endswith("_annotated"))
    out = []
    for r in raws:
        ann = r.with_name(r.stem + "_annotated.png")
        out.append((r.stem, ann if ann.exists() else None, r))
    return out


def embed(p, max_w=1600):
    im = Image.open(p)
    if im.width > max_w:
        im = im.resize((max_w, int(im.height * max_w / im.width)))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=84)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def page_link(cfg, p):
    return abs_url(cfg, p) if p.startswith("/") or p.startswith("http") else p


def main():
    proj = project(sys.argv[1])
    cfg = load_site(proj)
    D = rjson(proj / "issues_draft.json")
    I = D["issues"]
    order = list(LEVELS)
    I.sort(key=lambda i: (order.index(i["level"]), i["id"]))
    title = D.get("title") or f"{cfg['name']} {cfg['lang']['label']}網站檢核報告"
    meta = [("檢核網址", cfg["start_url"]), ("檢核日期", D.get("date", "")), ("檢核語系", cfg["lang"]["label"]),
            ("檢核範圍", D.get("scope", "")), ("檢核寬度", D.get("widths", "")), ("檢核方式", D.get("method", "")),
            ("對照資料", D.get("reference", ""))]
    meta = [(k, v) for k, v in meta if v]
    cnt = {k: sum(1 for i in I if i["level"] == k) for k in LEVELS}
    missing = [i["id"] for i in I if i.get("shots") and not shot_files(proj, i["id"])]
    if missing:
        print("以下問題還沒有截圖（請先跑 annotate.py）：", ", ".join(missing))

    # Markdown
    md = [f"# {title}", ""] + [f"- {k}：{v}" for k, v in meta] + ["", "## 給設計師的 AI：這份文件怎麼用", "", GUIDE, "", "## 總覽", "",
                                                                  "| 等級 | 數量 | 說明 |", "|---|---|---|"]
    md += [f"| {LEVELS[k]} | {cnt[k]} | {LEVEL_DESC[k]} |" for k in LEVELS]
    md += ["", "| 編號 | 等級 | 面向 | 問題 |", "|---|---|---|---|"]
    md += [f"| {i['id']} | {LEVELS[i['level']]} | {i['aspect']} | {i['title']} |" for i in I]
    md.append("")
    for k in LEVELS:
        grp = [i for i in I if i["level"] == k]
        if not grp:
            continue
        md += [f"## {LEVELS[k]}", ""]
        for i in grp:
            md += [f"### {i['id']}｜{i['title']}", "", f"- 面向：{i['aspect']}",
                   f"- 頁面：{'、'.join(page_link(cfg, p) for p in i['pages'])}", f"- 寬度：{i.get('widths', '')}",
                   f"- 現況：{i['current']}", f"- 問題：{i['problem']}", f"- 建議修正結果：{i['fix']}", f"- 修改位置：{i['where']}"]
            if i.get("note"):
                md.append(f"- 備註：{i['note']}")
            md.append("")
            for key, ann, raw in shot_files(proj, i["id"]):
                rel = lambda p: str(p.relative_to(proj))
                if ann:
                    md += [f"![{key} 標註版]({rel(ann)})", "", f"原圖：`{rel(raw)}`", ""]
                else:
                    md += [f"![{key}]({rel(raw)})", ""]
    if D.get("recheck"):
        md += ["## 上一輪問題的複核結果", "", "| 上一輪編號 | 問題 | 這次狀態 | 說明 |", "|---|---|---|---|"]
        md += [f"| {r['prev_id']} | {r['title']} | {r['status']} | {r.get('note', '')} |" for r in D["recheck"]]
        md.append("")
    md += ["## 檢查過、沒有問題的項目", ""] + [f"- {x}" for x in D.get("checked_ok", [])] + [""]
    md += ["## 這次沒有涵蓋的範圍", ""] + [f"- {x}" for x in D.get("not_covered", [])] + [""]
    md += ["## 資料夾說明", "", "- `evidence/issues/<編號>/`：每個問題的截圖，`_annotated` 結尾是標註版。",
           "- `evidence/pages/<頁面>/`：每一頁各寬度的整頁截圖。", "- `issues.json`：本報告的機器可讀版。", ""]
    (proj / "檢核報告.md").write_text("\n".join(md), encoding="utf-8")

    # HTML
    e = html.escape
    css = """:root{--bg:#f6f5f2;--card:#fff;--ink:#1f2328;--mute:#5f6670;--line:#dcd9d2;--a:#b42318;--b:#b54708;--c:#3a5a8c;--d:#6b4fa0}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#15171a;--card:#1e2126;--ink:#e8e6e1;--mute:#a1a7b0;--line:#33383f;--a:#ff8a7a;--b:#f5b062;--c:#8fb4ea;--d:#bda6ee}}
:root[data-theme=dark]{--bg:#15171a;--card:#1e2126;--ink:#e8e6e1;--mute:#a1a7b0;--line:#33383f;--a:#ff8a7a;--b:#f5b062;--c:#8fb4ea;--d:#bda6ee}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.75 -apple-system,"PingFang TC","Noto Sans TC",sans-serif}
main{max-width:1040px;margin:0 auto;padding:32px 16px 80px}h1{font-size:28px;line-height:1.3;margin:0 0 8px}h2{font-size:21px;margin:48px 0 16px;padding-bottom:8px;border-bottom:2px solid var(--line)}
.meta{color:var(--mute);font-size:14px}.meta div{margin:2px 0}
table{border-collapse:collapse;width:100%;font-size:14px;background:var(--card)}th,td{border:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}th{white-space:nowrap}
.wrap{overflow-x:auto}.issue{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;margin:0 0 20px}
.issue h3{margin:0 0 12px;font-size:18px;line-height:1.45}.tag{display:inline-block;font-size:14px;font-weight:700;padding:0 8px;border-radius:99px;border:1.5px solid currentColor;margin-right:8px;vertical-align:1px}
.A{color:var(--a)}.B{color:var(--b)}.C{color:var(--c)}.D{color:var(--d)}
dl{margin:0;display:grid;grid-template-columns:7.5em 1fr;gap:6px 12px;font-size:15px}dt{color:var(--mute)}dd{margin:0;overflow-wrap:anywhere}
dd.fix{font-weight:600}figure{margin:16px 0 0}figure img{max-width:100%;max-height:900px;display:block;border:1px solid var(--line);border-radius:6px;background:#000}
figcaption{font-size:14px;color:var(--mute);margin-top:4px}details{margin-top:8px}summary{cursor:pointer;color:var(--mute);font-size:14px}ul{padding-left:1.3em}a{color:inherit}
@media (max-width:600px){dl{grid-template-columns:1fr}dt{margin-top:6px}}"""
    h = [f"<!doctype html><html lang='zh-Hant'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(title)}</title><style>{css}</style></head><body><main>",
         f"<h1>{e(title)}</h1><div class='meta'>" + "".join(f"<div>{e(k)}：{e(v)}</div>" for k, v in meta) + "</div>",
         "<h2>總覽</h2><div class='wrap'><table><tr><th>等級</th><th>數量</th><th>說明</th></tr>"
         + "".join(f"<tr><td class='{k}'><b>{e(LEVELS[k])}</b></td><td>{cnt[k]}</td><td>{e(LEVEL_DESC[k])}</td></tr>" for k in LEVELS) + "</table></div>",
         "<div class='wrap' style='margin-top:16px'><table><tr><th>編號</th><th>等級</th><th>面向</th><th>問題</th></tr>"
         + "".join(f"<tr><td><a href='#{e(i['id'])}'>{e(i['id'])}</a></td><td class='{i['level']}'>{e(LEVELS[i['level']])}</td><td>{e(i['aspect'])}</td><td>{e(i['title'])}</td></tr>" for i in I)
         + "</table></div>"]
    for k in LEVELS:
        grp = [i for i in I if i["level"] == k]
        if not grp:
            continue
        h.append(f"<h2 class='{k}'>{e(LEVELS[k])}</h2>")
        for i in grp:
            pages = "<br>".join(f"<a href='{e(page_link(cfg, p))}' target='_blank' rel='noopener'>{e(page_link(cfg, p))}</a>" if (p.startswith('/') or p.startswith('http')) else e(p) for p in i["pages"])
            rows = [("面向", e(i["aspect"])), ("頁面", pages), ("寬度", e(i.get("widths", ""))), ("現況", e(i["current"])), ("問題", e(i["problem"])),
                    ("建議修正結果", e(i["fix"])), ("修改位置", e(i["where"]))] + ([("備註", e(i["note"]))] if i.get("note") else [])
            figs = ""
            for key, ann, raw in shot_files(proj, i["id"]):
                main_img = ann or raw
                figs += f"<figure><img loading='lazy' src='{embed(main_img)}' alt='{e(key)}'><figcaption>{e(key)}{' 標註版' if ann else ''}</figcaption>"
                if ann:
                    figs += f"<details><summary>看原圖（沒有標記）</summary><img loading='lazy' src='{embed(raw)}' alt='{e(key)} 原圖' style='max-width:100%;margin-top:8px'></details>"
                figs += "</figure>"
            h.append(f"<section class='issue' id='{e(i['id'])}'><h3><span class='tag {i['level']}'>{e(LEVELS[i['level']])}</span>{e(i['id'])}｜{e(i['title'])}</h3><dl>"
                     + "".join(f"<dt>{a}</dt><dd{' class=fix' if a == '建議修正結果' else ''}>{b}</dd>" for a, b in rows) + "</dl>" + figs + "</section>")
    if D.get("recheck"):
        h.append("<h2>上一輪問題的複核結果</h2><div class='wrap'><table><tr><th>上一輪編號</th><th>問題</th><th>這次狀態</th><th>說明</th></tr>"
                 + "".join(f"<tr><td>{e(r['prev_id'])}</td><td>{e(r['title'])}</td><td>{e(r['status'])}</td><td>{e(r.get('note', ''))}</td></tr>" for r in D["recheck"]) + "</table></div>")
    h.append("<h2>檢查過、沒有問題的項目</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in D.get("checked_ok", [])) + "</ul>")
    h.append("<h2>這次沒有涵蓋的範圍</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in D.get("not_covered", [])) + "</ul></main></body></html>")
    (proj / "檢核報告.html").write_text("".join(h), encoding="utf-8")

    # issues.json
    js = []
    for i in I:
        shots = [str((ann or raw).relative_to(proj)) for _, ann, raw in shot_files(proj, i["id"])]
        js.append({"id": i["id"], "level": LEVELS[i["level"]], "aspect": i["aspect"], "title": i["title"],
                   "pages": [page_link(cfg, p) for p in i["pages"]], "widths": i.get("widths", ""), "current": i["current"], "problem": i["problem"],
                   "expected_after_fix": i["fix"], "where_to_change": i["where"], "note": i.get("note", ""), "screenshots": shots})
    wjson(proj / "issues.json", {"site": cfg["start_url"], "language": cfg["language"], "date": D.get("date"), "issues": js,
                                 "recheck": D.get("recheck", []), "checked_ok": D.get("checked_ok", []), "not_covered": D.get("not_covered", [])})
    print("問題數", len(I), {LEVELS[k]: cnt[k] for k in LEVELS}, "→", proj / "檢核報告.html")


if __name__ == "__main__":
    main()
