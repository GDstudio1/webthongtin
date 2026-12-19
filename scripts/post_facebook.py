#!/usr/bin/env python3
"""Đăng bài nổi bật mới nhất lên Fanpage qua Facebook Graph API."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from data_io import DATA_DIR, atomic_write_json, load_json, slugify
from config import SITE_URL

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PAGE_ID = os.getenv("FB_PAGE_ID", "").strip()
PAGE_ACCESS_TOKEN = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()
API_VERSION = "v27.0"

ARTICLES_PATH = DATA_DIR / "articles.json"
POSTED_LOG_PATH = DATA_DIR / "posted_fb.json"


def article_public_url(article: dict) -> str:
    """Ưu tiên link bài viết trên website; nếu chưa cấu hình SITE_URL thì dùng nguồn."""
    if SITE_URL:
        return "%s/bai/%s.html" % (SITE_URL.rstrip("/"), slugify(article.get("id") or article.get("title") or "bai-viet"))
    return str(article.get("source_url") or "")


def post_photo_to_fanpage(article: dict):
    tags = [str(tag).lstrip("#").replace(" ", "") for tag in (article.get("tags") or [])]
    tags_str = " ".join("#" + tag for tag in tags if tag)
    link = article_public_url(article)
    link_line = ("👉 Đọc chi tiết: %s\n" % link) if link else ""

    caption = (
        "🔥 [%s] %s\n\n%s\n\n%s%s"
        % (
            str(article.get("category") or "").upper(),
            article.get("title", ""),
            article.get("summary", ""),
            link_line,
            tags_str,
        )
    )

    url = "https://graph.facebook.com/%s/%s/photos" % (API_VERSION, PAGE_ID)
    payload = {
        "url": article.get("image_url", ""),
        "message": caption.strip(),
        "access_token": PAGE_ACCESS_TOKEN,
    }

    response = requests.post(url, data=payload, timeout=30)
    try:
        body = response.json()
    except ValueError:
        body = {"raw": response.text[:300]}
    return response.status_code, body


def main() -> int:
    if not PAGE_ID or not PAGE_ACCESS_TOKEN:
        print("Bỏ qua Facebook: chưa cấu hình FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN (.env).")
        return 0
    if PAGE_ID == "YOUR_PAGE_ID" or PAGE_ACCESS_TOKEN == "YOUR_PAGE_ACCESS_TOKEN":
        print("Bỏ qua Facebook: cấu hình vẫn là giá trị mẫu.")
        return 0

    try:
        articles = load_json(ARTICLES_PATH, [])
        posted_ids = load_json(POSTED_LOG_PATH, [])
    except Exception as exc:  # noqa: BLE001
        print("Lỗi đọc dữ liệu: %s" % exc)
        return 1

    if not isinstance(articles, list):
        print("Lỗi: articles.json phải là mảng.")
        return 1
    if not isinstance(posted_ids, list):
        posted_ids = []

    candidates = [
        item for item in articles
        if isinstance(item, dict)
        and item.get("featured")
        and item.get("id") not in posted_ids
        and item.get("image_url")
    ]

    if not candidates:
        print("Không có bài nổi bật mới nào cần đăng lên Facebook.")
        return 0

    latest = candidates[0]
    print("Đang đăng bài: %s..." % latest.get("title", ""))

    try:
        status_code, result = post_photo_to_fanpage(latest)
    except requests.RequestException as exc:
        print("Lỗi mạng khi gọi Facebook: %s" % exc)
        return 1

    if status_code == 200 and isinstance(result, dict) and result.get("id"):
        print("✅ Đăng thành công! Post ID: %s" % result["id"])
        posted_ids.append(latest["id"])
        atomic_write_json(POSTED_LOG_PATH, posted_ids)
        return 0

    print("❌ Lỗi khi đăng Facebook (%s): %s" % (status_code, result))
    return 1


if __name__ == "__main__":
    sys.exit(main())
