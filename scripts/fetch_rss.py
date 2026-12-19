#!/usr/bin/env python3
"""
Lấy tin mới từ các nguồn RSS uy tín (khai báo trong data/rss_sources.json)
và ghi ra data/news_feed.json để hiển thị khối "Tin nhanh" trên web.

- Chỉ lưu tiêu đề, trích đoạn ngắn, tên nguồn và link gốc (không chép toàn văn).
- Bỏ tin cũ hơn `max_age_days`, gộp trùng theo link, mỗi nguồn tối đa 3 tin/chuyên mục.
- Đánh dấu `used: true` nếu link đã được dùng làm source_url trong data/articles.json.
- Nguồn tiếng Anh (`"lang": "en"`) được dịch tiêu đề + trích đoạn sang tiếng Việt
  (`translated: true`, giữ `title_original`); dịch lỗi thì bỏ tin, không hiện tiếng Anh.

Chạy: python scripts/fetch_rss.py
"""
import re
import sys
import html
import unicodedata
import concurrent.futures as cf
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from data_io import DATA_DIR, fold, load_json, atomic_write_json

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SOURCES_FILE = DATA_DIR / "rss_sources.json"
OUTPUT_FILE = DATA_DIR / "news_feed.json"
ARTICLES_FILE = DATA_DIR / "articles.json"

VN_TZ = timezone(timedelta(hours=7))
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; WebThongTin/1.0; RSS reader)"}
PER_SOURCE_CAP = 3
EXCERPT_LEN = 220


def parse_date(text: str):
    """Đọc các định dạng ngày gặp trong RSS: RFC 822, ISO 8601, 'MM/DD/YYYY h:mm:ss AM'."""
    text = (text or "").strip()
    if not text:
        return None
    dt = None
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        pass
    if dt is None:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            pass
    if dt is None:
        try:
            dt = datetime.strptime(text, "%m/%d/%Y %I:%M:%S %p")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)  # Báo Việt Nam thường ghi giờ địa phương không kèm múi giờ
    return dt.astimezone(VN_TZ)


def clean_text(raw: str) -> str:
    text = BeautifulSoup(html.unescape(raw or ""), "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > EXCERPT_LEN:
        text = text[:EXCERPT_LEN].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return text


def normalize_link(url: str) -> str:
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, "", ""))


def matches_keywords(text: str, keywords) -> bool:
    if not keywords:
        return True
    folded = fold(text)
    for kw in keywords:
        if kw.isupper():  # Viết tắt như "AI": so khớp đúng chữ hoa để tránh nhầm chữ "ai" tiếng Việt
            if re.search(r"(?<![\w])" + re.escape(kw) + r"(?![\w])", text):
                return True
        elif re.search(r"(?<![\w])" + re.escape(fold(kw)) + r"(?![\w])", folded):
            return True
    return False


IMAGE_EXT = re.compile(r"\.(jpe?g|png|webp|gif)(\?|$)", re.I)


def extract_image(entry) -> str:
    """Ảnh minh họa có sẵn trong feed: enclosure / media:content / media:thumbnail / <img> trong mô tả."""
    for tag in entry.find_all(["enclosure", "content", "thumbnail"]):
        url = (tag.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        if (tag.get("type") or "").startswith("image") or tag.get("medium") == "image" \
                or tag.name == "thumbnail" or IMAGE_EXT.search(url):
            return url
    for tag in entry.find_all(["description", "summary", "content", "encoded"]):
        img = BeautifulSoup(html.unescape(tag.get_text()), "html.parser").find("img")
        src = (img.get("data-src") or img.get("src") or "").strip() if img else ""
        if src.startswith("http"):
            return src
    return ""


def fetch_og_image(url: str) -> str:
    """Dự phòng cho feed không kèm ảnh: lấy og:image / twitter:image của trang bài gốc."""
    try:
        resp = requests.get(url, timeout=15, headers=HEADERS)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.content, "html.parser")
        for attrs in ({"property": "og:image"}, {"name": "twitter:image"}):
            meta = soup.find("meta", attrs=attrs)
            content = (meta.get("content") or "").strip() if meta else ""
            if content.startswith("http"):
                return content
    except Exception:
        pass
    return ""


def fetch_source(category: str, source: dict):
    resp = requests.get(source["url"], timeout=20, headers=HEADERS)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "xml")
    entries = soup.find_all("item") or soup.find_all("entry")
    items = []
    for entry in entries:
        title = clean_text(entry.title.get_text()) if entry.title else ""
        link_tag = entry.find("link")
        link = ""
        if link_tag is not None:
            link = (link_tag.get("href") or link_tag.get_text() or "").strip()
        desc_tag = entry.find(["description", "summary", "content"])
        excerpt = clean_text(desc_tag.get_text()) if desc_tag else ""
        date_tag = entry.find(["pubDate", "published", "updated", "dc:date"])
        published = parse_date(date_tag.get_text()) if date_tag else None
        if not title or not link.startswith("http"):
            continue
        if not matches_keywords(title + " " + excerpt, source.get("keywords")):
            continue
        items.append({
            "category": category,
            "title": title,
            "link": link,
            "source": source["name"],
            "lang": source.get("lang", "vi"),
            "published": published,
            "excerpt": excerpt,
            "image": extract_image(entry),
        })
    return items


TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
VI_MARKS = re.compile(r"[đĐ̛̣̀́̂̃̆̉]")


def looks_vietnamese(text: str) -> bool:
    """Có dấu tiếng Việt (sau khi tách dấu NFD) → coi là tiếng Việt."""
    return bool(VI_MARKS.search(unicodedata.normalize("NFD", text or "")))


def translate_vi(text: str) -> str:
    """Dịch Anh → Việt qua dịch vụ Google Translate công khai (không cần API key)."""
    if not text:
        return ""
    resp = requests.get(TRANSLATE_URL, headers=HEADERS, timeout=15, params={
        "client": "gtx", "sl": "en", "tl": "vi", "dt": "t", "q": text,
    })
    resp.raise_for_status()
    return "".join(seg[0] for seg in resp.json()[0] if seg and seg[0]).strip()


def localize(item: dict, cache: dict, stats: dict) -> bool:
    """Tin nguồn tiếng Anh → dịch tiêu đề + trích đoạn. Trả False nếu không dịch được (bỏ tin)."""
    if item.get("lang", "vi") == "vi":
        return True
    original = item["title"]
    old = cache.get(normalize_link(item["link"]))
    if old and old.get("title_original") == original:
        item["title"], item["excerpt"] = old["title"], old.get("excerpt", "")
        stats["reused"] += 1
    else:
        try:
            title_vi = translate_vi(original)
            excerpt_vi = clean_text(translate_vi(item["excerpt"]))
        except Exception as exc:
            print(f"  ⚠ Không dịch được '{original[:50]}': {exc}")
            stats["failed"] += 1
            return False
        if not looks_vietnamese(title_vi):
            stats["failed"] += 1
            return False
        item["title"], item["excerpt"] = clean_text(title_vi), excerpt_vi
        stats["new"] += 1
    item["title"] = item["title"][:1].upper() + item["title"][1:]  # máy dịch hay để chữ đầu viết thường
    item["title_original"] = original
    item["translated"] = True
    return True


def main() -> int:
    config = load_json(SOURCES_FILE, None)
    if not config or not isinstance(config.get("sources"), dict):
        print(f"❌ Không đọc được {SOURCES_FILE}")
        return 1

    max_age = timedelta(days=int(config.get("max_age_days", 3)))
    per_category = int(config.get("max_items_per_category", 12))
    now = datetime.now(VN_TZ)

    articles = load_json(ARTICLES_FILE, []) or []
    used_links = {normalize_link(a["source_url"]) for a in articles if a.get("source_url")}

    jobs = [(cat, src) for cat, srcs in config["sources"].items() for src in srcs]
    results, errors = {}, []
    with cf.ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(fetch_source, cat, src): (cat, src) for cat, src in jobs}
        for fut in cf.as_completed(futures):
            cat, src = futures[fut]
            try:
                results[(cat, src["name"])] = fut.result()
            except Exception as exc:
                errors.append({"source": src["name"], "url": src["url"], "error": str(exc)[:200]})
                print(f"  ⚠ {src['name']}: {exc}")

    # Bản dịch của lần chạy trước (theo link) để không phải dịch lại mỗi giờ
    previous = load_json(OUTPUT_FILE, {}) or {}
    cache = {normalize_link(it["link"]): it for it in previous.get("items", []) if it.get("translated")}
    stats = {"new": 0, "reused": 0, "failed": 0}

    seen = set()
    output = []
    for cat, srcs in config["sources"].items():
        pool_items = []
        for src in srcs:
            fresh = [
                it for it in results.get((cat, src["name"]), [])
                if it["published"] and now - it["published"] <= max_age
            ]
            fresh.sort(key=lambda it: it["published"], reverse=True)
            pool_items.extend(fresh[:PER_SOURCE_CAP])
        pool_items.sort(key=lambda it: it["published"], reverse=True)

        kept = 0
        for it in pool_items:
            key = normalize_link(it["link"])
            if key in seen:
                continue
            seen.add(key)
            if not localize(it, cache, stats):
                continue  # không dịch được → bỏ, lấy tin kế tiếp
            it["used"] = key in used_links
            it["published"] = it["published"].isoformat(timespec="minutes")
            output.append(it)
            kept += 1
            if kept >= per_category:
                break
        print(f"  ✓ {cat}: {kept} tin")

    if not output:
        print("❌ Không lấy được tin nào — giữ nguyên news_feed.json cũ.")
        return 1

    missing = [it for it in output if not it["image"]]
    if missing:
        with cf.ThreadPoolExecutor(max_workers=10) as pool:
            for it, img in zip(missing, pool.map(lambda it: fetch_og_image(it["link"]), missing)):
                it["image"] = img
    print(f"  🖼 Có ảnh: {sum(1 for it in output if it['image'])}/{len(output)} tin")
    print(f"  🌐 Dịch sang tiếng Việt: {stats['new']} mới, {stats['reused']} dùng lại, {stats['failed']} bỏ (lỗi dịch)")

    atomic_write_json(OUTPUT_FILE, {
        "updated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "items": output,
        "errors": errors,
    }, backup=False)
    print(f"Hoàn tất: {len(output)} tin từ {len(jobs) - len(errors)}/{len(jobs)} nguồn → {OUTPUT_FILE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
