#!/usr/bin/env python3
"""
Script sinh bài viết mới cho data/articles.json sử dụng freellmapi
- Tìm source_url cho từng chuyên mục (qua Brave Search hoặc nguồn RSS)
- Fetch nội dung từ source
- Dùng freellmapi viết lại thành bài báo
- Cập nhật articles.json (prepend, tránh trùng, đánh dấu featured)
"""
import os
import sys
import json
import logging
import re
import requests
import hashlib
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from bs4 import BeautifulSoup

# Add scripts to path
sys.path.insert(0, str(Path(__file__).parent))
from freellmapi_client import get_client, FreellmAPIError
from config import CATEGORIES, CATEGORY_IMAGES
from data_io import DATA_DIR, slugify, load_json, atomic_write_json

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Cấu hình logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("generate_articles")

ARTICLES_FILE = DATA_DIR / "articles.json"

# Nguồn tin theo chuyên mục: dùng chung danh sách RSS uy tín trong data/rss_sources.json
CATEGORY_SOURCES = {
    category: [src["url"] for src in sources]
    for category, sources in (load_json(DATA_DIR / "rss_sources.json", {}) or {}).get("sources", {}).items()
}


def generate_article_id(category: str, title: str) -> str:
    """Tạo ID slug ASCII duy nhất cho bài viết từ category + title hash."""
    today = datetime.now().strftime("%Y-%m-%d")
    hash_input = f"{category}-{title}".encode("utf-8")
    short_hash = hashlib.md5(hash_input).hexdigest()[:8]
    return f"{today}-{slugify(category)}-{short_hash}"


def fetch_rss_articles(rss_url: str, max_items: int = 5) -> List[Dict]:
    """Lấy danh sách bài từ RSS feed"""
    try:
        response = requests.get(rss_url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0 (compatible; WebThongTin/1.0)"
        })
        response.raise_for_status()

        try:
            soup = BeautifulSoup(response.content, "xml")
        except Exception:
            # Thiếu lxml → vẫn đọc được phần lớn feed bằng html.parser
            soup = BeautifulSoup(response.content, "html.parser")
        items = soup.find_all("item")[:max_items]

        articles = []
        for item in items:
            title = item.title.text.strip() if item.title else ""
            link = item.link.text.strip() if item.link else ""
            description = item.description.text.strip() if item.description else ""
            pub_date = item.pubDate.text.strip() if item.pubDate else ""

            if title and link:
                articles.append({
                    "title": title,
                    "source_url": link,
                    "description": description,
                    "pub_date": pub_date,
                })
        return articles
    except Exception as e:
        logger.warning(f"Không fetch được RSS {rss_url}: {e}")
        return []


def fetch_article_content(url: str) -> Optional[str]:
    """Fetch nội dung chi tiết từ URL bài viết"""
    try:
        response = requests.get(url, timeout=20, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        response.raise_for_status()

        soup = BeautifulSoup(response.content, "html.parser")

        # Thử các selector phổ biến
        content_selectors = [
            "article",
            ".article-content",
            ".post-content",
            ".entry-content",
            ".content-detail",
            "#main-content",
            "main",
        ]

        content = ""
        for selector in content_selectors:
            elem = soup.select_one(selector)
            if elem:
                content = elem.get_text(separator="\n", strip=True)
                break

        # Fallback: lấy toàn bộ text body
        if not content:
            body = soup.find("body")
            if body:
                content = body.get_text(separator="\n", strip=True)

        # Giới hạn độ dài
        if len(content) > 8000:
            content = content[:8000] + "..."

        return content if len(content) > 200 else None

    except Exception as e:
        logger.warning(f"Không fetch được content từ {url}: {e}")
        return None


def load_existing_articles() -> List[Dict]:
    """Đọc articles.json hiện tại"""
    try:
        data = load_json(ARTICLES_FILE, [])
        return data if isinstance(data, list) else []
    except json.JSONDecodeError as e:
        logger.error(f"Lỗi đọc articles.json: {e}")
        return []


def is_duplicate(new_article: Dict, existing_articles: List[Dict]) -> bool:
    """Kiểm tra trùng lặp bằng source_url hoặc title hash"""
    new_source = new_article.get("source_url", "")
    new_title = new_article.get("title", "")

    for art in existing_articles:
        if art.get("source_url") == new_source and new_source:
            return True
        if art.get("title", "").lower() == new_title.lower() and new_title:
            return True
    return False


def save_articles(articles: List[Dict]):
    """Ghi articles.json an toàn (file tạm + backup bản cũ)."""
    atomic_write_json(ARTICLES_FILE, articles)
    logger.info(f"Đã lưu {len(articles)} bài viết vào {ARTICLES_FILE}")


def generate_article_for_category(category: str, client) -> Optional[Dict]:
    """Sinh 1 bài viết cho 1 chuyên mục"""
    logger.info(f"Đang sinh bài cho chuyên mục: {category}")

    # Lấy source từ RSS
    sources = CATEGORY_SOURCES.get(category, [])
    all_candidates = []

    for rss_url in sources:
        articles = fetch_rss_articles(rss_url, max_items=3)
        for art in articles:
            art["category"] = category
            all_candidates.append(art)

    if not all_candidates:
        logger.warning(f"Không có candidate nào cho {category}")
        return None

    # Thử từng candidate cho đến khi thành công
    for candidate in all_candidates:
        source_url = candidate["source_url"]
        logger.info(f"Thử source: {source_url}")

        # Fetch nội dung chi tiết
        content = fetch_article_content(source_url)
        if not content:
            logger.warning(f"Bỏ qua - không lấy được content: {source_url}")
            continue

        # Kết hợp title + content để gửi cho LLM
        full_source = f"Tiêu đề: {candidate['title']}\n\nNội dung:\n{content}"

        try:
            # Gọi freellmapi generate article
            result = client.generate_article(full_source, category)

            content = str(result.get("content") or "")
            word_count = len(re.sub(r"<[^>]+>", " ", content).split())
            if word_count < 250:
                logger.warning("Bài quá ngắn (%d từ) cho %s → thử nguồn khác", word_count, source_url)
                continue

            tags = [str(tag).lstrip("#").strip() for tag in (result.get("tags") or []) if str(tag).strip()]
            if not tags:
                tags = [category]

            # Build article object
            article = {
                "id": generate_article_id(category, result["title"]),
                "category": category,
                "featured": False,  # Sẽ set featured sau
                "title": result["title"],
                "summary": result["summary"],
                "content": content,
                "author": f"Ban Biên Tập {category}",
                "date": datetime.now().strftime("%Y-%m-%d"),
                "read_time": result.get("read_time") or f"{max(1, round(word_count / 200))} phút đọc",
                "image_url": result.get("image_url") or CATEGORY_IMAGES.get(category, ""),
                "tags": tags,
                "source_url": source_url,
            }

            logger.info(f"✅ Sinh thành công: {article['title']} ({word_count} từ)")
            return article

        except FreellmAPIError as e:
            logger.error(f"Lỗi freellmapi cho {source_url}: {e}")
            continue
        except Exception as e:
            logger.error(f"Lỗi không mong đợi: {e}")
            continue

    logger.error(f"Không sinh được bài nào cho {category}")
    return None


def main():
    logger.info("=== BẮT ĐẦU SINH NỘI DUNG BÀI VIẾT ===")

    # Khởi tạo client
    try:
        client = get_client()
    except ValueError as e:
        logger.error(f"❌ {e}")
        sys.exit(1)

    # Đọc bài cũ
    existing = load_existing_articles()
    existing_ids = {a.get("id") for a in existing}
    existing_sources = {a.get("source_url") for a in existing if a.get("source_url")}

    logger.info(f"Số bài hiện có: {len(existing)}")

    # Sinh bài mới cho từng category
    new_articles = []
    for category in CATEGORIES:
        article = generate_article_for_category(category, client)
        if article:
            # Check trùng lại lần nữa
            if article["id"] not in existing_ids and article["source_url"] not in existing_sources:
                new_articles.append(article)
                existing_ids.add(article["id"])
                existing_sources.add(article["source_url"])
            else:
                logger.info(f"Bỏ qua bài trùng: {article['title']}")

    if not new_articles:
        logger.warning("Không có bài mới nào được sinh")
        return

    # Bỏ featured của các bài cũ để trang chủ chỉ nổi bật bài mới nhất
    for old_article in existing:
        old_article["featured"] = False

    # Đánh dấu featured: 1-2 bài nổi bật nhất (ưu tiên AI, Tài chính, Công nghệ)
    featured_priority = ["AI", "Tài chính", "Công nghệ", "Du lịch", "Trending"]
    featured_count = 0
    max_featured = 2

    # Sắp xếp new_articles theo priority
    new_articles.sort(key=lambda a: featured_priority.index(a["category"]) if a["category"] in featured_priority else 99)

    for article in new_articles:
        if featured_count < max_featured:
            article["featured"] = True
            featured_count += 1

    # Prepend bài mới lên đầu
    all_articles = new_articles + existing

    # Giới hạn tổng số bài (giữ 50 bài gần nhất)
    if len(all_articles) > 50:
        all_articles = all_articles[:50]
        logger.info("Đã giới hạn 50 bài gần nhất")

    # Lưu
    save_articles(all_articles)

    logger.info(f"=== HOÀN TẤT: Đã thêm {len(new_articles)} bài mới ===")
    for art in new_articles:
        featured_mark = " ⭐" if art["featured"] else ""
        logger.info(f"  - [{art['category']}] {art['title']}{featured_mark}")


if __name__ == "__main__":
    main()