# Đưa web lên Internet miễn phí (không cần mua hosting)

Đây là web **tĩnh** (HTML/CSS/JS + JSON), nên mọi dịch vụ static hosting đều chạy được,
không cần máy chủ, không cần database. Dưới đây là 3 cách miễn phí, xếp theo độ dễ.

---

## Cách 1 — GitHub Pages (khuyến nghị, đã có sẵn workflow)

**Miễn phí:** repo public, băng thông 100 GB/tháng, HTTPS, tên miền phụ `*.github.io`,
gắn tên miền riêng miễn phí.

1. Tạo repo trên GitHub (public), ví dụ `webthongtin`.
2. Trong thư mục dự án:

```bash
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/<tên-bạn>/webthongtin.git
git push -u origin main
```

3. Vào **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. Mỗi lần push lên `main`, workflow `.github/workflows/pages.yml` sẽ tự:
   `validate_data.py` → `build_article_pages.py` → deploy.
5. Web có tại `https://<tên-bạn>.github.io/webthongtin/`.

Sau khi có URL, mở `site.config.json` và điền:

```json
{ "site_url": "https://<tên-bạn>.github.io/webthongtin" }
```

rồi commit lại để canonical, `og:url` và `sitemap.xml` được sinh đúng.

> Lưu ý: nếu deploy vào thư mục con (`/webthongtin/`), mọi đường dẫn trong site đang là
> tương đối nên vẫn chạy đúng — không cần sửa gì.

---

## Cách 2 — Cloudflare Pages

**Miễn phí:** băng thông không giới hạn, CDN toàn cầu, HTTPS, 500 lần build/tháng.

1. Đăng nhập `dash.cloudflare.com` → **Workers & Pages → Create → Pages → Connect to Git**.
2. Chọn repo, cấu hình:
   - **Framework preset:** None
   - **Build command:** `python scripts/build_article_pages.py` (hoặc để trống nếu đã build sẵn)
   - **Build output directory:** `/`
3. Deploy → nhận URL `https://<tên>.pages.dev`.

Điền `site_url` trong `site.config.json` bằng URL `.pages.dev` (hoặc tên miền riêng).

---

## Cách 3 — Netlify Drop (nhanh nhất, không cần Git)

1. Vào `app.netlify.com/drop`.
2. Kéo **cả thư mục** `F:\ORCA\webthongtin` vào trang.
3. Nhận URL ngay sau vài giây. Muốn cập nhật thì kéo lại thư mục (hoặc nối Git để tự động).

---

## Việc cần làm trước khi deploy

| Việc | Lệnh / file |
|---|---|
| Kiểm tra dữ liệu | `python scripts/validate_data.py` |
| Sinh lại trang bài viết, RSS, 404 | `python scripts/build_article_pages.py` |
| Điền tên miền thật | `site.config.json` → `site_url` |
| Kiểm tra link nội bộ | mở web, bấm thử menu + 1 bài viết |

## Những gì KHÔNG chạy trên static hosting

- `scripts/post_facebook.py` (cần token, nên chạy trên máy hoặc GitHub Actions có secret).
- `scripts/generate_articles.py` (cần `FREELLM_API_KEY`).
- Gửi form newsletter (cần endpoint riêng; hiện form chỉ hiển thị thông báo demo trung thực).

### Tự động cập nhật tin RSS + giá mỗi giờ (đã cài sẵn)
Workflow `.github/workflows/pages.yml` có lịch `cron: "17 * * * *"` — **mỗi giờ** GitHub tự:
`fetch_rss.py` → `fetch_webgia.py` → `validate_data.py` → commit `data/news_feed.json` + `data/indices.json`
→ `build_article_pages.py` → deploy. Không cần bật máy, miễn phí với repo public.

- Chạy ngay không cần đợi: tab **Actions → Deploy static site to GitHub Pages → Run workflow**.
- Bot commit dữ liệu mỗi giờ, nên **luôn `git pull --rebase` trước khi sửa/push** để tránh lệch nhánh.
- Đổi tần suất: sửa dòng `cron` (giờ UTC). Ví dụ `"17 */3 * * *"` = 3 giờ/lần.
- GitHub có thể chạy lịch trễ vài phút khi hệ thống bận; nếu Actions báo lịch bị tạm dừng,
  vào tab Actions bấm bật lại.

## Tên miền riêng (tùy chọn)

Mua tên miền (~200–300k/năm) rồi trỏ về:
- GitHub Pages: thêm file `CNAME` chứa tên miền + bản ghi CNAME `www` → `<tên>.github.io`.
- Cloudflare Pages: **Custom domains → Set up a domain**, DNS do Cloudflare quản lý.

Hosting vẫn miễn phí; chỉ tên miền là khoản duy nhất phải trả nếu bạn muốn.
