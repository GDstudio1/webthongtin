# Hướng dẫn vận hành dự án WEB THÔNG TIN 24/7

## 1. Kiến trúc dự án
- Giao diện tĩnh nằm ở `index.html` và `assets/js/app.js`; điều hướng bằng hash
  (`#/`, `#/muc/<slug>`, `#/tim-kiem/<query>`).
- Mỗi bài viết có URL riêng: `bai/<slug>.html` (sinh tự động, KHÔNG sửa tay).
  `bai/`, `feed.xml`, `robots.txt`, `404.html`, `sitemap.xml` là **file sinh ra** — mọi thay đổi
  phải thực hiện trong `data/articles.json` rồi chạy `scripts/build_article_pages.py`.
- Toàn bộ nội dung và số liệu nằm tách biệt trong thư mục `data/`:
  - `data/indices.json`: Giá vàng (SJC, XAU/USD), dầu (Brent, WTI), VN-Index, BTC, USD/VND.
  - `data/trending_raw.json`: Dữ liệu thô do người biên tập nhập (hashtag, views, growth thật).
  - `data/trending.json`: Bản đã chuẩn hóa để hiển thị, do `analyze_trending.py` sinh ra.
  - `data/articles.json`: Danh sách bài viết thuộc 5 chuyên mục: `Công nghệ`, `AI`, `Du lịch`, `Tài chính`, `Trending`.
  - `data/rss_sources.json`: Danh sách nguồn RSS uy tín theo chuyên mục (người dùng tự sửa được).
  - `data/news_feed.json`: Tin nhanh lấy từ RSS (tiêu đề, trích đoạn, link gốc), do `fetch_rss.py` sinh ra.
- Script tự động hóa nằm trong `scripts/`:
  - `scripts/validate_data.py`: Kiểm tra schema, trùng `id`, định dạng ngày, độ dài bài.
  - `scripts/build_article_pages.py`: Sinh trang bài viết + RSS + robots + 404 (+ sitemap nếu có `site_url`).
  - `scripts/analyze_trending.py`: Chuẩn hóa `trending_raw.json` → `trending.json`, không scrape, không bịa số.
  - `scripts/fetch_rss.py`: Đọc `rss_sources.json` → ghi `news_feed.json` (hiển thị khối "Tin nhanh").
    Mọi tin hiển thị phải là tiếng Việt: nguồn `"lang": "en"` được tự dịch (nhãn "Bản dịch"), dịch lỗi thì bỏ tin.
  - `scripts/fetch_webgia.py`: Lấy giá từ webgia.com (không có RSS) → cập nhật `indices.json`
    (Vàng SJC, XAU, WTI, Brent, BTC, USD/VND Vietcombank, xăng RON 95). VN-Index vẫn cập nhật tay.
  - `scripts/generate_articles.py`: (tùy chọn) Sinh bài bằng freellmapi, cần `FREELLM_API_KEY`; dùng chung nguồn trong `rss_sources.json`.
  - `scripts/data_io.py`: Ghi JSON nguyên tử (atomic) + backup vào `data/backups/`.
  - `scripts/post_facebook.py`: Tự động đăng bài nổi bật mới nhất lên Fanpage qua Graph API.
  - `scripts/auto_run.bat`: Chạy định kỳ qua Windows Task Scheduler.
- `site.config.json`: chứa `site_url` (canonical, OG `url`, sitemap) và `site_name`.
- `.github/workflows/pages.yml`: mỗi giờ GitHub Actions tự chạy `fetch_rss.py` + `fetch_webgia.py`, commit
  `data/news_feed.json` + `data/indices.json` rồi deploy. Trước khi sửa `data/` và push: `git pull --rebase`.

## 2. Quy tắc khi sửa code
- KHÔNG sửa cấu trúc `index.html` hoặc `app.js` khi chỉ được yêu cầu cập nhật tin tức hoặc chỉ số.
- KHÔNG sửa trực tiếp `bai/*.html`, `feed.xml`, `robots.txt`, `404.html`.
- Luôn kiểm tra tính hợp lệ của JSON (không dư dấu phẩy, đúng encoding UTF-8) sau khi ghi vào thư mục `data/`.
- Sau mỗi lần cập nhật dữ liệu, chạy `python scripts/validate_data.py` rồi
  `python scripts/build_article_pages.py`; chỉ báo hoàn tất khi validate trả về `KẾT QUẢ: OK`.

## 3. Quy trình tự động cập nhật nội dung ("Cập nhật tin mới")
Khi nhận lệnh cập nhật nội dung, thực hiện tuần tự.
- **Công cụ tìm kiếm:** dùng MCP **Brave Search** — `brave_web_search` (tin tức/web) và `brave_local_search` (địa điểm, doanh nghiệp). Để đọc nội dung chi tiết từ link nguồn: dùng `WebFetch` nếu có sẵn, ngược lại dùng `Bash` chạy `curl -sL "<link>"`.
1. **Cập nhật chỉ số (`data/indices.json`):** Chạy `python scripts/fetch_webgia.py` trước (tự cập nhật vàng, dầu, BTC, USD/VND, xăng).
   Chỉ tìm kiếm tay những mục script báo lỗi và VN-Index; cập nhật `price`, `change`, `is_up`, `updated_at` của mục đó.
   Mục có `"flat": true` là chưa có giá hôm trước để so sánh — không tự điền mức tăng/giảm.
2. **Cập nhật xu hướng:** tìm top hashtag thật trên TikTok Việt Nam (Endless Social radar,
   TikTok Creative Center, bài tổng hợp uy tín…), ghi vào `data/trending_raw.json` với
   `hashtag`, `platform`, `views`, `growth`, `summary` → chạy `python scripts/analyze_trending.py`.
   Không scrape trực tiếp, không điền số liệu ước lượng hoặc "đang cập nhật".
3. **Viết bài mới (`data/articles.json`):**
   - Chạy `python scripts/fetch_rss.py` trước; ưu tiên chọn tin từ `data/news_feed.json`
     (mục có `"used": false`) làm nguồn, đọc bài gốc qua link rồi mới viết lại. Chỉ dùng Brave Search khi RSS không có tin phù hợp.
   - Tìm 1 tin nổi bật, có giá trị thông tin cao cho MỖI chuyên mục: `Công nghệ`, `AI`, `Du lịch`, `Tài chính`, `Trending` (tổng 5 bài/lần chạy).
   - Kiểm tra `id` và `source_url` trong `data/articles.json` để đảm bảo không trùng bài cũ.
   - **Tóm tắt** nội dung thành trường `summary` (1–2 câu ngắn gọn, hiển thị trên thẻ bài).
   - Viết lại bài báo bằng tiếng Việt tự nhiên, mạch lạc, chia đoạn `<p>`, `<h3>`, `<blockquote>` rõ ràng (dài khoảng 300–500 từ/bài), lưu vào trường `content`.
   - **Thêm minh họa:** điền `image_url` bằng ảnh phù hợp chủ đề (Unsplash `https://images.unsplash.com/...` hoặc ảnh tự chọn), kèm `tags` 2–3 từ khóa.
     Mỗi bài một ảnh riêng — KHÔNG dùng lại ảnh của bài khác (validate sẽ cảnh báo "dùng trùng ảnh"); kiểm tra ảnh tải được trước khi dùng.
   - Điền đủ `author`, `date` (định dạng `YYYY-MM-DD`), `read_time` (vd `"4 phút đọc"`) và `source_url` (link nguồn thật).
   - Chèn thêm các bài mới lên **đầu mảng** trong `data/articles.json` và đánh dấu `"featured": true` cho 1-2 bài nổi bật nhất (đặt `false` cho các bài cũ để tránh tích tụ).
   - `id` phải là slug ASCII duy nhất, ví dụ `2026-12-09-vn-index-tang-29-diem`.
4. **Build lại trang tĩnh và kiểm tra:**
   - `python scripts/validate_data.py` → phải ra `KẾT QUẢ: OK`.
   - `python scripts/build_article_pages.py` → sinh `bai/<slug>.html`, `feed.xml`, `robots.txt`, `404.html`.
   - Nếu bài có HTML lạ, build script sẽ tự lọc theo allowlist; không chèn `<script>` vào `content`.
