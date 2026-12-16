# -*- coding: utf-8 -*-
"""所有工具共用：專案資料夾、設定檔、視窗寬度、語系、瀏覽器啟動、頁面清單。"""
import csv, hashlib, json, re, sys
from pathlib import Path
from urllib.parse import urlparse, urljoin

TOOLS = Path(__file__).resolve().parent
KIT = TOOLS.parent

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
VIEWPORTS = {
    "d1920": {"viewport": {"width": 1920, "height": 1080}},
    "d1440": {"viewport": {"width": 1440, "height": 900}},
    "d1280": {"viewport": {"width": 1280, "height": 720}},
    "t1024": {"viewport": {"width": 1024, "height": 768}, "has_touch": True},
    "t768": {"viewport": {"width": 768, "height": 1024}, "has_touch": True},
    "m390": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True, "device_scale_factor": 2, "user_agent": MOBILE_UA},
    "m360": {"viewport": {"width": 360, "height": 740}, "is_mobile": True, "has_touch": True, "device_scale_factor": 2, "user_agent": MOBILE_UA},
}
VP_LABEL = {"d1920": "桌機 1920", "d1440": "桌機 1440", "d1280": "筆電 1280", "t1024": "平板橫向 1024",
            "t768": "平板直向 768", "m390": "手機 390", "m360": "手機 360"}

# 語系：瀏覽器語系、圖片文字辨識語言、哪些文字算「混進別的語系」
LANGS = {
    "en": {"label": "英文", "locale": "en-US", "ocr": ["en-US"], "foreign": "cjk"},
    "zh-Hant": {"label": "繁體中文", "locale": "zh-TW", "ocr": ["zh-Hant", "en-US"], "foreign": "hans"},
    "zh-Hans": {"label": "簡體中文", "locale": "zh-CN", "ocr": ["zh-Hans", "en-US"], "foreign": "kana_hangul"},
    "ja": {"label": "日文", "locale": "ja-JP", "ocr": ["ja-JP", "en-US"], "foreign": "hangul"},
    "ko": {"label": "韓文", "locale": "ko-KR", "ocr": ["ko-KR", "en-US"], "foreign": "kana"},
}
# 常見的簡體專用字（繁體網站出現就列為疑似簡體字；只收繁體不會用的字形）
HANS_ONLY = ("们这个说时会来对动产么为门见过还进关开间实际业务总员价车东电话页网络确认联购买单设计应该点击费优语书报钱银专图标质级记让识请谢读写选择热国岁变边条样头题证运输营销"
             "经发号简体万与无从众区医华卫历压厅县参双吗响团园围场块坚处备复夹奖妈学宝宽导层币师带帮广库废张归当录彻忆态怀惊战扩护担拥挤换据携数断旧显机杂权极构检楼欢气汇没沟济浏测湾满灯炼"
             "爱现环画种积称签类线练组细终结给统继续维综编缩罗职肤脑节艺药获虑观规视览订讯议讲论访评试诚详课谁调贵资赏转软轻载较辅达迁远连迟递邮钟链锁错长闭问闻阅队阶陆险随隐难项须顾"
             "预领频颜风飞饮馆驾验鱼鸡黄齐龙仅传伤储儿内军农净则刚创删剧办劳势协卖厂")

LEVELS = {"A": "必修（對外曝光前）", "B": "應修", "C": "建議優化", "D": "待業主或專案確認"}
LEVEL_DESC = {"A": "錯字、錯價、聯絡資訊錯誤、未翻譯、佔位圖、壞連結、字被切掉，訪客一眼就會看到",
              "B": "前後不一致、容易誤解、版面瑕疵",
              "C": "不影響閱讀，但建議處理",
              "D": "資料來源互相矛盾或需要先決定方向，請業主或專案窗口確認後再改"}
ASPECTS = ["資料正確性", "版面與裝置尺寸", "文字與用詞", "圖片", "功能與連結"]


def project(arg):
    p = Path(arg).expanduser()
    if not p.exists():
        p = KIT / "projects" / arg
    if not (p / "site.json").exists():
        sys.exit(f"找不到專案設定檔：{p / 'site.json'}")
    return p.resolve()


def rjson(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def wjson(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load_site(proj):
    cfg = rjson(proj / "site.json")
    cfg.setdefault("language", "zh-Hant")
    if cfg["language"] not in LANGS:
        sys.exit(f"site.json 的 language 只能是：{', '.join(LANGS)}")
    u = urlparse(cfg["start_url"])
    cfg.setdefault("origin", f"{u.scheme}://{u.netloc}")
    cfg.setdefault("scope_prefix", u.path if u.path.endswith("/") else (u.path.rsplit("/", 1)[0] + "/"))
    cfg.setdefault("viewports", ["d1920", "d1440", "d1280", "t1024", "t768", "m390", "m360"])
    cfg.setdefault("main_viewport", "d1440")
    cfg.setdefault("mobile_viewport", "m390")
    cfg.setdefault("max_pages", 150)
    cfg.setdefault("exclude", [])
    cfg.setdefault("dismiss", [])
    cfg.setdefault("min_font_px", 12)
    cfg.setdefault("wait_ms", 800)
    cfg.setdefault("browser_channel", "chrome")
    cfg["lang"] = LANGS[cfg["language"]]
    return cfg


def slug(url):
    u = urlparse(url)
    s = u.path.strip("/").replace("/", "_") or "root"
    if u.query:
        s += "__" + re.sub(r"[^a-z0-9]+", "-", u.query.lower()).strip("-")
    s = re.sub(r"[^\w\-]+", "-", s)
    if len(s) > 80:
        s = s[:60] + "-" + hashlib.sha1(s.encode()).hexdigest()[:8]
    return s


def template_key(url):
    """把網址裡的數字與代號換掉，同一種版型的頁面會得到同一個鍵。"""
    path = urlparse(url).path
    parts = []
    for seg in path.strip("/").split("/"):
        if re.fullmatch(r"\d+", seg) or re.fullmatch(r"[\w-]*\d[\w-]*", seg) and len(seg) > 6:
            parts.append("#")
        else:
            parts.append(seg)
    return "/" + "/".join(parts)


def load_pages(proj, which="all"):
    """which：all（全部）、reps（每種版型一頁）、或以逗號分隔的頁面代號。"""
    d = rjson(proj / "data" / "pages.json")
    if not d:
        sys.exit("還沒有頁面清單，請先執行 discover.py")
    pages = d["pages"]
    if which == "all":
        return pages
    if which == "reps":
        return [p for p in pages if p.get("rep")]
    want = set(which.split(","))
    return [p for p in pages if p["slug"] in want]


def launch(p, cfg):
    ch = cfg.get("browser_channel") or None
    try:
        return p.chromium.launch(channel=ch, headless=True, timeout=60000) if ch else p.chromium.launch(headless=True, timeout=60000)
    except Exception:
        return p.chromium.launch(headless=True, timeout=60000)


class browser_lock:
    """同一個專案一次只讓一個工具開瀏覽器連網站（子代理平行工作時，peek 與 annotate 會在這裡排隊），避免同時大量連線被網站拒絕。"""
    def __init__(self, proj):
        self.path = Path(proj) / "data" / ".browser.lock"

    def __enter__(self):
        import fcntl, time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.path, "w")
        t0 = time.time()
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() - t0 > 2 and not getattr(self, "_told", False):
                    print("另一個工具正在開這個網站，排隊等待中…", flush=True)
                    self._told = True
                time.sleep(1)
        return self

    def __exit__(self, *a):
        import fcntl
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def new_context(b, cfg, vp):
    return b.new_context(locale=cfg["lang"]["locale"], **VIEWPORTS[vp])


def dismiss(page, cfg, wait=True):
    """關掉進站彈窗、Cookie 提示（只按設定檔列出的關閉鈕，不送出任何資料）。
    彈窗常是程式晚一點才插入的，wait=True 時每個關閉鈕最多等 dismiss_wait_ms 讓它出現；捲完整頁後會再用 wait=False 補試一次。"""
    hit = []
    for sel in cfg.get("dismiss", []):
        try:
            if wait:
                try:
                    page.wait_for_selector(sel, state="visible", timeout=cfg.get("dismiss_wait_ms", 4000))
                except Exception:
                    pass
            loc = page.locator(sel)
            if loc.count() and loc.first.is_visible():
                loc.first.click(timeout=3000)
                page.wait_for_timeout(1500)
                hit.append(sel)
        except Exception:
            pass
    return hit


def settle(page):
    """慢慢捲到底再回頂端，讓延遲載入的圖片與動畫都出現。"""
    h = page.evaluate("document.documentElement.scrollHeight")
    vh = page.viewport_size["height"]
    y = 0
    while y < h and y < 40000:
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(180)
        y += int(vh * 0.8)
        h = page.evaluate("document.documentElement.scrollHeight")
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(300)
    page.evaluate("window.scrollTo(0, 0)")
    try:
        page.wait_for_function("[...document.images].every(i => i.complete)", timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(700)


def read_csv(p):
    p = Path(p)
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]
    return [r for r in rows if any(r.values())]


def abs_url(cfg, path_or_url):
    return urljoin(cfg["origin"] + "/", path_or_url)


def verified_shots(proj, cfg, issues, result):
    """逐張核對草稿、標註紀錄和檔案，避免把舊圖或缺圖交付。"""
    from PIL import Image

    files = {}
    errors = list(result.get("_errors", [])) if issues else []
    for issue in issues:
        iid = issue["id"]
        files[iid] = []
        if not issue.get("shots"):
            errors.append(f"{iid} 未指定截圖")
            continue
        for n, shot in enumerate(issue["shots"], 1):
            target = shot.get("image") or shot.get("vp", cfg["main_viewport"])
            key = f"{iid}_{n}_{target}"
            record = result.get(key, {})
            if record.get("id") != iid or record.get("page") != shot.get("page") or record.get("error"):
                errors.append(f"{key} " + (record.get("error") or "缺少相符的標註紀錄"))
                continue
            boxes = record.get("boxes", [])
            if not boxes or record.get("missing") or len(boxes) != len(shot.get("boxes", [])):
                errors.append(f"{key} 紅框定位不完整")
            folder = proj / "evidence" / "issues" / iid
            raw, ann = folder / f"{key}.png", folder / f"{key}_annotated.png"
            for path in (raw, ann):
                try:
                    with Image.open(path) as im:
                        im.verify()
                except (OSError, SyntaxError, ValueError):
                    errors.append(f"{path.name} 缺檔或無法讀取")
            files[iid].append((key, ann, raw))
    if errors:
        sys.exit("截圖未通過，請修正後重跑 annotate.py，暫停交付：\n" + "\n".join(errors))
    return files
