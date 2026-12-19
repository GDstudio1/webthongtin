#!/usr/bin/env python3
"""Kiểm tra nhanh tính hợp lệ của data/*.json trước khi build/đăng bài."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

CATEGORIES = {"Công nghệ", "AI", "Du lịch", "Tài chính", "Trending"}
ARTICLE_FIELDS = ["id", "category", "title", "summary", "content", "author", "date", "read_time", "image_url", "tags"]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

errors: List[str] = []
warnings: List[str] = []


def load(name: str) -> Any:
    path = DATA_DIR / name
    if not path.exists():
        errors.append("Thiếu file data/%s" % name)
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        errors.append("data/%s không hợp lệ: %s" % (name, exc))
        return None


def check_articles() -> None:
    data = load("articles.json")
    if data is None:
        return
    if not isinstance(data, list) or not data:
        errors.append("articles.json phải là mảng có ít nhất 1 bài")
        return

    ids = set()
    images: Dict[str, str] = {}
    featured = 0
    for index, article in enumerate(data):
        label = "articles[%d]" % index
        if not isinstance(article, dict):
            errors.append("%s không phải object" % label)
            continue

        for field in ARTICLE_FIELDS:
            if not article.get(field):
                errors.append("%s thiếu trường '%s'" % (label, field))

        article_id = str(article.get("id") or "")
        if article_id:
            if article_id in ids:
                errors.append("Trùng id bài viết: %s" % article_id)
            ids.add(article_id)
            if not re.match(r"^[a-z0-9][a-z0-9-]*$", article_id):
                warnings.append("id nên là slug ASCII (a-z, 0-9, gạch nối): %s" % article_id)

        if article.get("category") not in CATEGORIES:
            errors.append("%s có category lạ: %r" % (label, article.get("category")))

        if not DATE_RE.match(str(article.get("date") or "")):
            errors.append("%s có date sai định dạng YYYY-MM-DD: %r" % (label, article.get("date")))

        if not isinstance(article.get("tags"), list) or not article.get("tags"):
            errors.append("%s thiếu mảng tags" % label)

        image = str(article.get("image_url") or "")
        if image and not image.startswith(("http://", "https://")):
            warnings.append("%s image_url không phải URL tuyệt đối" % label)
        image_key = image.split("?")[0]
        if image_key in images:
            warnings.append("%s dùng trùng ảnh với %s" % (label, images[image_key]))
        elif image_key:
            images[image_key] = label

        source = str(article.get("source_url") or "")
        if not source:
            warnings.append("%s thiếu source_url" % label)
        elif not source.startswith(("http://", "https://")):
            warnings.append("%s source_url không phải URL tuyệt đối" % label)

        words = len(re.sub(r"<[^>]+>", " ", str(article.get("content") or "")).split())
        if words < 250:
            warnings.append("%s chỉ có %d từ (yêu cầu 300–500 từ)" % (label, words))

        if article.get("featured"):
            featured += 1

    if featured > 3:
        warnings.append("Có %d bài featured (nên 1–2 bài)" % featured)

    print("  Bài viết: %d bài, %d featured" % (len(data), featured))


def check_trending() -> None:
    data = load("trending.json")
    if data is None:
        return
    if not isinstance(data, dict) or not isinstance(data.get("trends"), list):
        errors.append("trending.json phải có mảng 'trends'")
        return
    trends = data["trends"]
    if not trends:
        errors.append("trending.json chưa có xu hướng nào")
        return
    for index, trend in enumerate(trends):
        if not isinstance(trend, dict):
            errors.append("trends[%d] không phải object" % index)
            continue
        for field in ("rank", "hashtag", "platform", "views", "growth", "summary"):
            if not trend.get(field):
                errors.append("trends[%d] thiếu '%s'" % (index, field))
        if trend.get("hashtag") and not str(trend["hashtag"]).startswith("#"):
            warnings.append("trends[%d] hashtag nên bắt đầu bằng #" % index)
    print("  Xu hướng: %d mục" % len(trends))


def check_indices() -> None:
    data = load("indices.json")
    if data is None:
        return
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        errors.append("indices.json phải có mảng 'items'")
        return
    items = data["items"]
    if not items:
        errors.append("indices.json chưa có chỉ số nào")
        return
    for index, item in enumerate(items):
        for field in ("name", "symbol", "price", "change", "category"):
            if not item.get(field):
                errors.append("items[%d] thiếu '%s'" % (index, field))
        if not isinstance(item.get("is_up"), bool):
            errors.append("items[%d].is_up phải là true/false" % index)
    print("  Chỉ số: %d mục (cập nhật: %s)" % (len(items), data.get("updated_at") or "chưa rõ"))


def check_site_config() -> None:
    path = ROOT / "site.config.json"
    if not path.exists():
        warnings.append("Chưa có site.config.json → dùng cấu hình mặc định")
        return
    try:
        with open(path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
        if not config.get("site_url"):
            warnings.append("site.config.json chưa có site_url → chưa tạo được sitemap/canonical tuyệt đối")
    except json.JSONDecodeError as exc:
        errors.append("site.config.json không hợp lệ: %s" % exc)


def main() -> int:
    print("== KIỂM TRA DỮ LIỆU ==")
    check_articles()
    check_trending()
    check_indices()
    check_site_config()

    if warnings:
        print("\nCảnh báo:")
        for item in warnings:
            print("  ⚠ %s" % item)

    if errors:
        print("\nLỗi:")
        for item in errors:
            print("  ✗ %s" % item)
        print("\nKẾT QUẢ: KHÔNG HỢP LỆ (%d lỗi)" % len(errors))
        return 1

    print("\nKẾT QUẢ: OK (%d cảnh báo)" % len(warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
