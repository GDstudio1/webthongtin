"""
Cấu hình freellmapi cho dự án WEB THÔNG TIN 24/7
Lấy API key từ biến môi trường FREELLM_API_KEY hoặc file .env
"""
import json
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def load_site_config():
    """Đọc site.config.json (nếu có)."""
    path = ROOT_DIR / "site.config.json"
    config = {"site_name": "THÔNG TIN 24/7", "site_url": ""}
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as handle:
                config.update(json.load(handle))
        except (OSError, json.JSONDecodeError):
            pass
    config["site_url"] = (os.getenv("SITE_URL") or config.get("site_url") or "").rstrip("/")
    return config


SITE_CONFIG = load_site_config()
SITE_URL = SITE_CONFIG.get("site_url", "")
SITE_NAME = SITE_CONFIG.get("site_name", "THÔNG TIN 24/7")

# Base URL freellmapi self-hosted
FREELLM_BASE_URL = os.getenv("FREELLM_BASE_URL", "http://localhost:3001/v1")

# API Key - ưu tiên biến môi trường, fallback đọc từ file .env
def get_freellm_api_key():
    key = os.getenv("FREELLM_API_KEY")
    if key:
        return key
    # Thử đọc từ file .env
    env_path = Path(__file__).parent.parent / ".env"
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("FREELLM_API_KEY="):
                    return line.split("=", 1)[1].strip()
    return None

FREELLM_API_KEY = get_freellm_api_key()

# Model: "auto" để freellmapi tự chọn provider tốt nhất (failover, load balance)
FREELLM_MODEL = os.getenv("FREELLM_MODEL", "auto")

# Timeout cho request (giây)
FREELLM_TIMEOUT = int(os.getenv("FREELLM_TIMEOUT", "120"))

# Retry settings
FREELLM_MAX_RETRIES = int(os.getenv("FREELLM_MAX_RETRIES", "3"))
FREELLM_RETRY_DELAY = float(os.getenv("FREELLM_RETRY_DELAY", "2.0"))

# Các danh mục bài viết
CATEGORIES = ["Công nghệ", "AI", "Du lịch", "Tài chính", "Trending"]

# Prompt hệ thống cho từng tác vụ
SYSTEM_PROMPTS = {
    "write_article": """Bạn là một biên tập viên báo chí chuyên nghiệp, viết bài bằng tiếng Việt tự nhiên, mạch lạc.
Yêu cầu:
- Viết lại nội dung từ nguồn (source_url) thành bài báo hoàn chỉnh 300-500 từ
- Cấu trúc: <p> đoạn mở đầu, <h3> tiêu đề phụ, <blockquote> nhấn mạnh, <p> đoạn kết
- Giọng văn: khách quan, súc tích, dễ hiểu, không sến súa
- Không bịa đặt thông tin, chỉ dùng dữ liệu từ nguồn
- Trả về JSON: {"title": "...", "summary": "...", "content": "...", "tags": ["...", "..."], "read_time": "X phút đọc", "image_url": "https://images.unsplash.com/..."}""",

    "analyze_trending": """Bạn là chuyên gia phân tích xu hướng mạng xã hội Việt Nam.
Nhiệm vụ: Từ dữ liệu hashtag TikTok thô, tạo ra summary ngắn gọn (1-2 câu) mô tả bản chất xu hướng.
Trả về JSON array với cấu trúc: [{"rank": 1, "hashtag": "...", "platform": "...", "views": "...", "growth": "...", "summary": "..."}]""",

    "generate_fb_caption": """Bạn là social media manager viết caption Facebook hấp dẫn.
Yêu cầu:
- Dạng: 🔥 [CHUYÊN MỤC] Tiêu đề\n\nTóm tắt\n\n👉 Link\n#hashtag1 #hashtag2
- Ngôn ngữ tự nhiên, thu hút, kêu gọi hành động nhẹ nhàng
- Độ dài: 3-5 dòng
- Trả về chuỗi caption đơn giản"""
}

# Unsplash image URLs theo chuyên mục (dự phòng khi LLM không trả về)
CATEGORY_IMAGES = {
    "Công nghệ": "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=1200&q=80",
    "AI": "https://images.unsplash.com/photo-1677442136019-21780ecad995?auto=format&fit=crop&w=1200&q=80",
    "Du lịch": "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=1200&q=80",
    "Tài chính": "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?auto=format&fit=crop&w=1200&q=80",
    "Trending": "https://images.unsplash.com/photo-1611162617474-5b21e879e113?auto=format&fit=crop&w=1200&q=80"
}