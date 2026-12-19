"""
Client gọi API freellmapi (OpenAI-compatible) cho dự án WEB THÔNG TIN 24/7
Hỗ trợ retry, exponential backoff, error handling và logging cơ bản.
"""
import os
import json
import time
import logging
import requests
from typing import Optional, Dict, List, Any
from dataclasses import dataclass

from config import (
    FREELLM_BASE_URL,
    FREELLM_API_KEY,
    FREELLM_MODEL,
    FREELLM_TIMEOUT,
    FREELLM_MAX_RETRIES,
    FREELLM_RETRY_DELAY,
    SYSTEM_PROMPTS,
    CATEGORY_IMAGES,
)

# Cấu hình logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("freellmapi")


@dataclass
class FreellmAPIError(Exception):
    """Lỗi khi gọi freellmapi"""
    status_code: int
    message: str
    retryable: bool = False


class FreellmAPIClient:
    """Client gọi API freellmapi với retry logic và error handling"""

    def __init__(
        self,
        base_url: str = FREELLM_BASE_URL,
        api_key: str = FREELLM_API_KEY,
        model: str = FREELLM_MODEL,
        timeout: int = FREELLM_TIMEOUT,
        max_retries: int = FREELLM_MAX_RETRIES,
        retry_delay: float = FREELLM_RETRY_DELAY,
    ):
        if not api_key:
            raise ValueError("FREELLM_API_KEY chưa được cấu hình. Hãy set biến môi trường hoặc tạo file .env")

        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        })

    def _request_with_retry(self, endpoint: str, payload: Dict) -> Dict:
        """Gọi API với retry exponential backoff"""
        url = f"{self.base_url}{endpoint}"

        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.post(url, json=payload, timeout=self.timeout)

                if response.status_code == 200:
                    return response.json()

                # Xử lý các lỗi có thể retry
                if response.status_code in (429, 500, 502, 503, 504):
                    if attempt < self.max_retries:
                        wait_time = self.retry_delay * (2 ** attempt)
                        logger.warning(f"API trả về {response.status_code}, retry sau {wait_time:.1f}s (lần {attempt + 1}/{self.max_retries})")
                        time.sleep(wait_time)
                        continue
                    raise FreellmAPIError(response.status_code, response.text, retryable=True)

                # Lỗi không retry được (400, 401, 403, 404...)
                error_msg = response.text
                try:
                    error_data = response.json()
                    error_msg = error_data.get("error", {}).get("message", response.text)
                except:
                    pass
                raise FreellmAPIError(response.status_code, error_msg, retryable=False)

            except requests.exceptions.Timeout:
                if attempt < self.max_retries:
                    wait_time = self.retry_delay * (2 ** attempt)
                    logger.warning(f"Timeout, retry sau {wait_time:.1f}s (lần {attempt + 1}/{self.max_retries})")
                    time.sleep(wait_time)
                    continue
                raise FreellmAPIError(408, "Request timeout", retryable=True)

            except requests.exceptions.ConnectionError as e:
                if attempt < self.max_retries:
                    wait_time = self.retry_delay * (2 ** attempt)
                    logger.warning(f"Connection error: {e}, retry sau {wait_time:.1f}s (lần {attempt + 1}/{self.max_retries})")
                    time.sleep(wait_time)
                    continue
                raise FreellmAPIError(503, f"Connection error: {e}", retryable=True)

        raise FreellmAPIError(500, "Max retries exceeded", retryable=False)

    def chat_completion(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        system_prompt: Optional[str] = None,
    ) -> str:
        """
        Gọi chat completions API và trả về nội dung response (string)
        """
        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        payload = {
            "model": self.model,
            "messages": full_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        logger.info(f"Gọi freellmapi: model={self.model}, messages={len(full_messages)}")
        result = self._request_with_retry("/chat/completions", payload)

        try:
            return result["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError) as e:
            logger.error(f"Response format không mong đợi: {result}")
            raise FreellmAPIError(500, f"Invalid response format: {e}")

    def chat_completion_json(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.5,
        max_tokens: int = 2000,
        system_prompt: Optional[str] = None,
    ) -> Dict:
        """
        Gọi chat completions và parse JSON từ response
        """
        content = self.chat_completion(messages, temperature, max_tokens, system_prompt)

        # Thử parse JSON từ content
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            # Thử extract JSON từ markdown code block
            import re
            match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    pass
            # Thử extract array JSON
            match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", content, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    pass
            logger.error(f"Không parse được JSON từ response: {content[:500]}")
            raise FreellmAPIError(500, "Response không phải JSON hợp lệ")

    def generate_article(self, source_url: str, category: str) -> Dict:
        """
        Sinh bài viết từ source_url cho category cho trước
        Trả về dict: title, summary, content, tags, read_time, image_url
        """
        prompt = f"""Hãy viết bài báo từ nguồn: {source_url}

Chuyên mục: {category}

Yêu cầu:
- Viết lại hoàn toàn bằng tiếng Việt tự nhiên, mạch lạc (300-500 từ)
- Cấu trúc HTML: <p> đoạn mở đầu, <h3> tiêu đề phụ, <blockquote> nhấn mạnh, <p> đoạn kết
- Không bịa đặt thông tin, chỉ dùng dữ liệu từ nguồn
- Trả về JSON đúng format sau (không thêm text khác):
{{
  "title": "Tiêu đề bài viết hấp dẫn",
  "summary": "Tóm tắt 1-2 câu ngắn gọn",
  "content": "<p>Đoạn mở đầu...</p><h3>Tiêu đề phụ</h3><p>Nội dung...</p><blockquote>Nhấn mạnh...</blockquote><p>Đoạn kết...</p>",
  "tags": ["tag1", "tag2", "tag3"],
  "read_time": "X phút đọc",
  "image_url": "https://images.unsplash.com/..."
}}"""

        try:
            result = self.chat_completion_json(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,
                max_tokens=3000,
                system_prompt=SYSTEM_PROMPTS["write_article"],
            )

            # Validate và fill defaults
            required_fields = ["title", "summary", "content", "tags", "read_time", "image_url"]
            for field in required_fields:
                if field not in result or not result[field]:
                    if field == "image_url":
                        result[field] = CATEGORY_IMAGES.get(category, CATEGORY_IMAGES["Trending"])
                    elif field == "tags":
                        result[field] = [category]
                    elif field == "read_time":
                        result[field] = "4 phút đọc"
                    else:
                        raise ValueError(f"Thiếu trường bắt buộc: {field}")

            return result

        except FreellmAPIError:
            raise
        except Exception as e:
            logger.error(f"Lỗi khi generate article: {e}")
            raise FreellmAPIError(500, f"Generate article failed: {e}")

    def analyze_trending(self, raw_trends: List[Dict]) -> List[Dict]:
        """
        Phân tích xu hướng TikTok thô, thêm summary cho từng trend
        """
        prompt = f"""Dữ liệu hashtag TikTok thô:
{json.dumps(raw_trends, ensure_ascii=False, indent=2)}

Hãy tạo summary ngắn gọn (1-2 câu) cho từng trend, mô tả bản chất xu hướng.
Trả về JSON array đúng cấu trúc (không thêm text khác):
[
  {{"rank": 1, "hashtag": "...", "platform": "...", "views": "...", "growth": "...", "summary": "..."}},
  ...
]"""

        try:
            result = self.chat_completion_json(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.5,
                max_tokens=2000,
                system_prompt=SYSTEM_PROMPTS["analyze_trending"],
            )

            if isinstance(result, list):
                return result
            elif isinstance(result, dict) and "trends" in result:
                return result["trends"]
            else:
                raise ValueError("Response không phải array trends")

        except FreellmAPIError:
            raise
        except Exception as e:
            logger.error(f"Lỗi khi analyze trending: {e}")
            raise FreellmAPIError(500, f"Analyze trending failed: {e}")

    def generate_fb_caption(self, article: Dict) -> str:
        """
        Sinh caption Facebook cho bài viết
        """
        prompt = f"""Bài viết:
- Chuyên mục: {article['category']}
- Tiêu đề: {article['title']}
- Tóm tắt: {article['summary']}
- Link nguồn: {article.get('source_url', 'THÔNG TIN 24/7')}
- Tags: {', '.join(article.get('tags', []))}

Hãy viết caption Facebook theo format:
🔥 [CHUYÊN MỤC] Tiêu đề

Tóm tắt

👉 Link
#hashtag1 #hashtag2

Trả về CHUỖI caption đơn giản (không JSON, không markdown)."""

        try:
            caption = self.chat_completion(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,
                max_tokens=500,
                system_prompt=SYSTEM_PROMPTS["generate_fb_caption"],
            )
            return caption.strip()

        except FreellmAPIError:
            raise
        except Exception as e:
            logger.error(f"Lỗi khi generate FB caption: {e}")
            # Fallback caption đơn giản
            tags_str = " ".join([f"#{tag.replace(' ', '')}" for tag in article.get("tags", [])])
            return (
                f"🔥 [{article['category'].upper()}] {article['title']}\n\n"
                f"{article['summary']}\n\n"
                f"👉 Đọc chi tiết tại: {article.get('source_url', 'THÔNG TIN 24/7')}\n"
                f"{tags_str}"
            )


# Singleton instance
_client: Optional[FreellmAPIClient] = None


def get_client() -> FreellmAPIClient:
    """Lấy singleton client instance"""
    global _client
    if _client is None:
        _client = FreellmAPIClient()
    return _client


if __name__ == "__main__":
    # Test nhanh
    try:
        client = get_client()
        print("✅ freellmapi client khởi tạo thành công")
        print(f"Base URL: {client.base_url}")
        print(f"Model: {client.model}")
    except Exception as e:
        print(f"❌ Lỗi: {e}")