# WEB THÔNG TIN 24/7 — Công nghệ, AI, Tài chính, Du lịch & Trending

Trang tin tạp chí điện tử đa chuyên mục, giao diện tĩnh và dữ liệu tách biệt hoàn toàn:
**chỉ cần ghi vào `data/*.json` để cập nhật nội dung, không phải sửa code giao diện.**

## Tính năng

- 5 chuyên mục: **Công nghệ, AI, Du lịch, Tài chính, Trending** + Trang chủ tổng hợp.
- Thanh **Chỉ số thị trường** chạy chữ (vàng SJC, XAU/USD, dầu Brent/WTI, VN-Index, BTC/USD,
  USD/VND) kèm modal **Bảng giá chi tiết** và nút tạm dừng.
- **Bảng xếp hạng xu hướng TikTok** và mạng xã hội.
- **Bài viết có URL riêng**: mỗi bài là một trang tĩnh `bai/<slug>.html`, mở trực tiếp được,
  có `title`, meta description, Open Graph, Twitter Card và JSON-LD `NewsArticle`.
- **Điều hướng bằng hash** (`#/`, `#/muc/<slug>`, `#/tim-kiem/<query>`) để chia sẻ được trạng thái.
- Tìm kiếm tức thì (bỏ dấu tiếng Việt), Dark/Light mode, bàn phím và skip-link đầy đủ.
- `feed.xml` (RSS), `robots.txt`, `404.html`, và `sitemap.xml` khi đã cấu hình `site_url`.

## Cấu trúc thư mục

```
webthongtin/
├── CLAUDE.md                   # Sổ tay quy tắc cho Claude Code
├── site.config.json            # site_url + site_name (điền trước khi deploy)
├── index.html                  # Khung giao diện + SEO + điều hướng hash
├── 404.html / feed.xml / robots.txt   # Sinh tự động bởi build script
├── bai/*.html                  # Trang bài viết tĩnh (sinh tự động)
├── assets/
│   ├── css/style.css           # Giao diện chung (light/dark, responsive)
│   ├── css/article.css         # Giao diện trang bài viết
│   └── js/app.js               # Render từ data/ + routing + tìm kiếm
├── data/
│   ├── indices.json            # Chỉ số: vàng, dầu, VN-Index, BTC, USD/VND
│   ├── trending.json           # Xu hướng đã chuẩn hóa (hiển thị trên web)
│   ├── trending_raw.json       # Dữ liệu thô do người biên tập nhập
│   ├── articles.json           # Kho bài viết 5 chuyên mục
│   ├── posted_fb.json          # Log bài đã đăng Facebook (tránh trùng)
│   └── backups/                # Bản sao lưu JSON trước mỗi lần ghi
└── scripts/
    ├── build_article_pages.py  # Sinh bai/*.html, feed.xml, robots.txt, 404, sitemap
    ├── validate_data.py        # Kiểm tra schema + chất lượng nội dung
    ├── analyze_trending.py     # Chuẩn hóa trending_raw.json → trending.json
    ├── generate_articles.py    # (tùy chọn) Sinh bài bằng freellmapi
    ├── post_facebook.py        # Đăng bài nổi bật lên Fanpage
    ├── data_io.py              # Ghi JSON nguyên tử, backup, slugify
    ├── config.py               # Đường dẫn gốc + cấu hình site
    └── auto_run.bat            # Pipeline chạy định kỳ (Task Scheduler)
```

## Cách chạy web

Trình duyệt chặn `fetch()` đọc JSON qua `file://`, nên hãy chạy bằng local server:

```bash
python -m http.server 8000
```

rồi mở **http://localhost:8000**. Trang bài viết tĩnh (`bai/…`) vẫn mở được trực tiếp
bằng `file://` nếu cần xem nhanh.

## Cập nhật nội dung

1. **Chỉ số** → `data/indices.json`.
2. **Xu hướng** → nhập dữ liệu thật vào `data/trending_raw.json`, rồi chạy
   `python scripts/analyze_trending.py`. Script chỉ ghi khi có tối thiểu 5 mục hợp lệ
   (có `hashtag`, `platform`, `views`, `growth`) và **không bao giờ tự bịa số liệu**.
3. **Bài viết** → `data/articles.json`. Mỗi bài gồm: `id` (slug ASCII), `category`,
   `featured`, `title`, `summary`, `content` (HTML), `author`, `date`, `read_time`,
   `image_url`, `tags`, `source_url`.
4. Sau khi sửa dữ liệu, luôn chạy:

```bash
python scripts/validate_data.py        # kiểm tra JSON + chất lượng bài
python scripts/build_article_pages.py  # sinh lại trang bài viết & feed
```

`build_article_pages.py` sẽ sanitize HTML (chỉ cho phép thẻ an toàn), nên nội dung lạ
không thể chèn script vào trang.

### Cấu hình tên miền

Mở `site.config.json` và điền `site_url` (ví dụ `https://tenmien.vn`) trước khi deploy.
Khi `site_url` trống, canonical/OG `url` và `sitemap.xml` sẽ không được sinh.

## Tự động hóa

```
Cập nhật tin mới
```

Claude Code làm theo `CLAUDE.md`: cập nhật chỉ số, chuẩn hóa xu hướng, viết 5 bài mới
(mỗi chuyên mục 1 bài), rồi build lại trang. Để chạy định kỳ, trỏ Windows Task Scheduler
tới `scripts/auto_run.bat` (script tự `cd` về thư mục dự án, ghi log vào `logs/`).

```bash
pip install -r requirements.txt   # requests, beautifulsoup4, lxml (chỉ cần cho crawler/API)
cp .env.example .env              # điền API key thật, KHÔNG commit file .env
```

## Đăng bài lên Facebook (tùy chọn)

```bash
set FB_PAGE_ID=YOUR_PAGE_ID
set FB_PAGE_ACCESS_TOKEN=YOUR_PAGE_ACCESS_TOKEN
python scripts/post_facebook.py
```

Script đọc bài `featured: true` mới nhất chưa đăng, gửi ảnh + caption lên Fanpage và ghi
log vào `data/posted_fb.json`. Nếu thiếu cấu hình, script bỏ qua an toàn (exit 0).
Khi đã có `site_url`, caption sẽ dẫn về trang bài viết trên web thay vì link nguồn ngoài.

> ⚠️ `FB_PAGE_ID`, `FB_PAGE_ACCESS_TOKEN`, `FREELLM_API_KEY` là thông tin nhạy cảm —
> chỉ để trong `.env` hoặc biến môi trường, không commit.

## Ghi chú

- Số liệu và bài viết được cập nhật từ nguồn báo chí thật; mỗi bài đều có `source_url` để đối chiếu.
- Ảnh minh họa dùng Unsplash (`images.unsplash.com`) — thay bằng ảnh riêng nếu cần.
- Thư mục `_backup_tintuc360/` chứa bản web cũ trước khi chuyển đổi; có thể xóa nếu không cần.
