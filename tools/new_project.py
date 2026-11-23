# -*- coding: utf-8 -*-
"""建立一次檢核的專案資料夾。

  new_project.py <專案名稱> <起始網址> --lang <語系> [--ref 對照資料.csv或.xlsx轉出的csv] [--glossary 品牌詞表.csv]
                 [--compare <另一語系的網址>] [--from <上一輪專案資料夾>]

語系：en（英文）、zh-Hant（繁體中文）、zh-Hans（簡體中文）、ja（日文）、ko（韓文）
--from：設計師修正後的複檢。沿用上一輪的設定、對照資料、品牌詞表，並帶入上一輪的問題清單供逐題複核。
"""
import argparse, datetime, shutil, sys
from pathlib import Path
from urllib.parse import urlparse
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import KIT, LANGS, rjson, wjson

REF_HEAD = "類別,項目,內容,資料來源,備註\n"
GLO_HEAD = "正確寫法,類別,語系,常見錯誤寫法,備註\n"


def xlsx_to_csv(src, dst):
    """Excel 第一個工作表轉成 CSV（UTF-8 加 BOM，Excel 直接開不會亂碼）。"""
    import csv
    from openpyxl import load_workbook
    ws = load_workbook(src, read_only=True, data_only=True).worksheets[0]
    with dst.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        for row in ws.iter_rows(values_only=True):
            if any(c not in (None, "") for c in row):
                w.writerow(["" if c is None else str(c).strip() for c in row])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("url")
    ap.add_argument("--lang", required=True, choices=list(LANGS))
    ap.add_argument("--ref")
    ap.add_argument("--glossary")
    ap.add_argument("--compare", default="")
    ap.add_argument("--from", dest="prev")
    a = ap.parse_args()

    stamp = datetime.date.today().strftime("%y%m%d")
    proj = KIT / "projects" / f"{a.name}_{stamp}"
    if proj.exists():
        sys.exit(f"專案資料夾已存在：{proj}")
    proj.mkdir(parents=True)
    tpl = rjson(KIT / "templates" / "site.json")
    tpl.pop("notes", None)
    if a.prev:
        prev = Path(a.prev).expanduser()
        if not prev.exists():
            prev = KIT / "projects" / a.prev
        tpl = rjson(prev / "site.json")
        for f in ("對照資料.csv", "品牌詞表.csv"):
            if (prev / f).exists():
                shutil.copy(prev / f, proj / f)
        draft = rjson(prev / "issues_draft.json")
        if draft:
            wjson(proj / "data" / "previous_issues.json", {"from": prev.name, "date": draft.get("date"), "issues": draft.get("issues", [])})
    u = urlparse(a.url)
    tpl["name"] = tpl.get("name") if a.prev and tpl.get("name") else a.name
    tpl["start_url"] = a.url
    tpl["language"] = a.lang
    tpl["scope_prefix"] = u.path if u.path.endswith("/") else (u.path.rsplit("/", 1)[0] + "/")
    if a.compare:
        tpl["compare_url"] = a.compare
    tpl["created"] = datetime.date.today().isoformat()
    wjson(proj / "site.json", tpl)
    for src, dst, head in ((a.ref, "對照資料.csv", REF_HEAD), (a.glossary, "品牌詞表.csv", GLO_HEAD)):
        if src and Path(src).suffix.lower() in (".xlsx", ".xlsm"):
            xlsx_to_csv(Path(src).expanduser(), proj / dst)
        elif src:
            shutil.copy(Path(src).expanduser(), proj / dst)
        elif not (proj / dst).exists():
            (proj / dst).write_text("﻿" + head, encoding="utf-8")
    for d in ("data", "evidence", "findings"):
        (proj / d).mkdir(exist_ok=True)
    print(proj)


if __name__ == "__main__":
    main()
