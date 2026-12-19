#!/usr/bin/env python3
"""
Cập nhật data/trending.json từ dữ liệu thô đã được kiểm chứng.

Vì TikTok Creative Center chặn scraping và dữ liệu hashtag rất dễ nhiễu,
script KHÔNG tự scrape và KHÔNG bịa số liệu. Quy trình:

  1. Claude Code / người biên tập tìm top hashtag thật (Brave Search, TikTok...)
     và ghi vào data/trending_raw.json.
  2. Chạy script này để chuẩn hóa + viết summary bằng freellmapi (nếu có key)
     rồi ghi ra data/trending.json.

Nếu thiếu file thô, script bỏ qua và giữ nguyên trending.json hiện tại.

Chạy:
  python scripts/analyze_trending.py
  python scripts/analyze_trending.py --input data/trending_raw.json --min-items 5
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).parent))
from freellmapi_client import get_client, FreellmAPIError
from data_io import DATA_DIR, load_json, atomic_write_json

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("analyze_trending")

RAW_FILE = DATA_DIR / "trending_raw.json"
TRENDING_FILE = DATA_DIR / "trending.json"
REQUIRED_FIELDS = ("hashtag", "platform", "views", "growth")


def normalize_hashtag(value: str) -> str:
    tag = str(value or "").strip()
    tag = re.sub(r"\s+", "", tag).lstrip("#")
    return ("#" + tag) if tag else ""


def clean_item(item: Dict, rank: int) -> Dict:
    return {
        "rank": rank,
        "hashtag": normalize_hashtag(item.get("hashtag")),
        "platform": str(item.get("platform") or "").strip(),
        "views": str(item.get("views") or "").strip(),
        "growth": str(item.get("growth") or "").strip(),
        "summary": str(item.get("summary") or "").strip(),
    }


def load_raw(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    try:
        data = load_json(path, [])
    except json.JSONDecodeError as exc:
        logger.error("Không đọc được %s: %s", path, exc)
        return []

    if isinstance(data, dict):
        data = data.get("trends", [])

    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def validate_items(items: List[Dict]) -> List[Dict]:
    valid: List[Dict] = []
    seen = set()

    for item in items:
        hashtag = normalize_hashtag(item.get("hashtag"))
        if not hashtag or len(hashtag) < 2 or len(hashtag) > 60:
            continue
        if hashtag.lower() in seen:
            continue
        if any(not str(item.get(field) or "").strip() for field in REQUIRED_FIELDS):
            logger.warning("Bỏ qua %s vì thiếu views/growth/platform thật", hashtag)
            continue
        if "đang cập nhật" in str(item.get("views", "")).lower():
            logger.warning("Bỏ qua %s vì views chưa có số liệu", hashtag)
            continue

        seen.add(hashtag.lower())
        valid.append(clean_item(item, len(valid) + 1))

    return valid


def enrich_summaries(items: List[Dict]) -> List[Dict]:
    try:
        client = get_client()
    except ValueError as exc:
        logger.warning("Không có FREELLM_API_KEY → giữ summary có sẵn. (%s)", exc)
        return items

    try:
        result = client.analyze_trending(items)
        if isinstance(result, list) and result:
            return [clean_item(item, index + 1) for index, item in enumerate(result) if isinstance(item, dict)]
    except FreellmAPIError as exc:
        logger.error("freellmapi lỗi: %s → giữ summary có sẵn", exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("Lỗi không mong đợi: %s → giữ summary có sẵn", exc)

    return items


def ensure_summary(item: Dict) -> Dict:
    if not item.get("summary"):
        item["summary"] = "Xu hướng %s đang được quan tâm trên %s." % (
            item.get("hashtag", ""),
            item.get("platform", "mạng xã hội"),
        )
    return item


def main() -> int:
    parser = argparse.ArgumentParser(description="Cập nhật trending.json từ dữ liệu thô.")
    parser.add_argument("--input", default=str(RAW_FILE), help="File JSON dữ liệu thô")
    parser.add_argument("--min-items", type=int, default=5, help="Số xu hướng tối thiểu để ghi")
    args = parser.parse_args()

    raw_path = Path(args.input)
    raw_items = load_raw(raw_path)

    if not raw_items:
        print("Bỏ qua cập nhật xu hướng: chưa có %s." % raw_path)
        print("Hãy tìm top hashtag thật rồi lưu vào file này (xem README/CLAUDE.md).")
        return 0

    valid = validate_items(raw_items)
    if len(valid) < args.min_items:
        print("Không cập nhật: chỉ có %d/%d xu hướng hợp lệ (cần %d)." % (len(valid), len(raw_items), args.min_items))
        print("Giữ nguyên trending.json hiện tại để tránh đăng dữ liệu rác.")
        return 1

    valid = [ensure_summary(item) for item in enrich_summaries(valid)[:5]]
    valid = [clean_item(item, index + 1) for index, item in enumerate(valid)]

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d"),
        "trends": valid,
    }

    atomic_write_json(TRENDING_FILE, payload)
    print("Đã cập nhật %d xu hướng vào %s" % (len(valid), TRENDING_FILE))
    for item in valid:
        print("  #%d %s — %s (%s)" % (item["rank"], item["hashtag"], item["views"], item["growth"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
