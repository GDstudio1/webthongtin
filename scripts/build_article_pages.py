#!/usr/bin/env python3
"""
Sinh trang HTML tĩnh cho từng bài viết (SEO + chia sẻ) từ data/articles.json.

Kết quả:
  bai/<slug>.html        Trang bài viết đầy đủ, có OG/Twitter/JSON-LD
  feed.xml               RSS 2.0 (20 bài mới nhất)
  sitemap.xml            Chỉ sinh khi đã cấu hình site_url
  robots.txt              robots.txt cơ bản
  404.html                Trang báo lỗi đơn giản

Cấu hình: site.config.json → "site_url" (vd: https://thongtin247.vn).
Có thể ghi đè bằng biến môi trường SITE_URL.

Chạy:  python scripts/build_article_pages.py
"""
from __future__ import annotations

import html as html_lib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ARTICLES_FILE = DATA_DIR / "articles.json"
CONFIG_FILE = ROOT / "site.config.json"
OUT_DIR = ROOT / "bai"

DEFAULT_CONFIG = {
    "site_name": "THÔNG TIN 24/7",
    "site_url": "",
    "description": "Tạp chí tin tức tổng hợp về công nghệ, AI, tài chính, du lịch và xu hướng số.",
    "author": "Ban Biên Tập",
    "locale": "vi_VN",
    "language": "vi-VN",
}

CATEGORY_SLUGS = {
    "Công nghệ": "cong-nghe",
    "AI": "ai",
    "Du lịch": "du-lich",
    "Tài chính": "tai-chinh",
    "Trending": "trending",
}

ALLOWED_TAGS = {
    "p", "br", "h2", "h3", "h4", "strong", "b", "em", "i", "u", "s",
    "ul", "ol", "li", "blockquote", "a", "figure", "figcaption", "img", "span",
}
VOID_TAGS = {"br", "img"}
ALLOWED_ATTRS = {
    "a": {"href", "title", "target", "rel"},
    "img": {"src", "alt", "title", "width", "height", "loading", "decoding"},
    "span": set(),
    "figure": set(),
    "figcaption": set(),
}
DANGEROUS_TAGS = {"script", "style", "iframe", "object", "embed", "form", "input", "button", "svg", "math", "link", "meta", "base"}
UNSAFE_URL = re.compile(r"^\s*(javascript|vbscript|data):", re.IGNORECASE)


class ContentSanitizer(HTMLParser):
    """Allowlist HTML đơn giản, chỉ dùng thư viện chuẩn."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip_tag: Optional[str] = None
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()

        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return

        if tag in DANGEROUS_TAGS:
            self._skip_tag = tag
            self._skip_depth = 1
            return

        if tag not in ALLOWED_TAGS:
            return

        cleaned = self._clean_attrs(tag, attrs)
        if tag in VOID_TAGS:
            self.parts.append("<%s%s>" % (tag, cleaned))
        else:
            self.parts.append("<%s%s>" % (tag, cleaned))

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()

        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth <= 0:
                    self._skip_tag = None
                    self._skip_depth = 0
            return

        if tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            self.parts.append("</%s>" % tag)

    def handle_data(self, data: str) -> None:
        if self._skip_tag:
            return
        self.parts.append(html_lib.escape(data, quote=False))

    def handle_comment(self, data: str) -> None:
        return

    @staticmethod
    def _clean_attrs(tag: str, attrs) -> str:
        allowed = ALLOWED_ATTRS.get(tag, set())
        out: List[str] = []

        for key, value in attrs:
            key = (key or "").lower()
            if key not in allowed or value is None:
                continue
            if key.startswith("on"):
                continue

            value = value.strip()
            if key in ("href", "src"):
                if UNSAFE_URL.match(value):
                    continue
                if key == "src" and value.startswith("//"):
                    value = "https:" + value

            out.append(' %s="%s"' % (key, html_lib.escape(value, quote=True)))

        if tag == "a":
            href = next((item for item in out if item.strip().startswith("href=")), "")
            if href and 'target=' not in "".join(out):
                out.append(' target="_blank" rel="noopener noreferrer"')
        if tag == "img":
            if not any(item.strip().startswith("src=") for item in out):
                return ""
            if not any(item.strip().startswith("alt=") for item in out):
                out.append(' alt=""')
            out.append(' loading="lazy" decoding="async"')

        return "".join(out)


def sanitize_html(raw: str) -> str:
    if not raw:
        return ""
    parser = ContentSanitizer()
    parser.feed(str(raw))
    parser.close()
    return "".join(parser.parts)


def fold(value: str) -> str:
    value = unicodedata.normalize("NFD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return value.replace("đ", "d").replace("Đ", "D").lower()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", fold(value)).strip("-")
    return slug or "bai-viet"


def esc(value) -> str:
    return html_lib.escape("" if value is None else str(value), quote=True)


def strip_tags(value: str) -> str:
    return re.sub(r"<[^>]+>", " ", str(value or ""))


def plain_text(value: str) -> str:
    return re.sub(r"\s+", " ", strip_tags(value)).strip()


def truncate(value: str, limit: int = 180) -> str:
    text = plain_text(value)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def load_config() -> Dict:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                config.update({k: v for k, v in data.items() if v is not None})
        except (OSError, json.JSONDecodeError) as exc:
            print("[CẢNH BÁO] Không đọc được site.config.json: %s" % exc)

    env_url = os.getenv("SITE_URL", "").strip()
    if env_url:
        config["site_url"] = env_url

    config["site_url"] = str(config.get("site_url") or "").strip().rstrip("/")
    return config


def absolute(config: Dict, path: str) -> str:
    if not path:
        return ""
    if re.match(r"^https?://", path):
        return path
    base = config.get("site_url") or ""
    return (base + "/" + path.lstrip("/")) if base else path


def article_slug(article: Dict) -> str:
    return slugify(article.get("id") or article.get("title") or "bai-viet")


def article_href(article: Dict) -> str:
    return "bai/%s.html" % article_slug(article)


def image_for(article: Dict) -> str:
    return str(article.get("image_url") or "https://picsum.photos/seed/%s/1200/675" % article_slug(article))


def read_time_for(article: Dict) -> str:
    value = str(article.get("read_time") or "").strip()
    if value:
        return value
    words = len(plain_text(article.get("content", "")).split())
    return "%d phút đọc" % max(1, round(words / 200))


def pub_datetime(article: Dict) -> datetime:
    raw = str(article.get("date") or "").strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.replace(tzinfo=timezone(timedelta(hours=7)))
        except ValueError:
            continue
    return datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=7)))


def rss_date(article: Dict) -> str:
    return pub_datetime(article).strftime("%a, %d %b %Y %H:%M:%S %z")


def iso_date(article: Dict) -> str:
    return pub_datetime(article).isoformat()


def display_date(article: Dict) -> str:
    raw = str(article.get("date") or "").strip()
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", raw)
    return "%s/%s/%s" % (match.group(3), match.group(2), match.group(1)) if match else raw


def source_host(url: str) -> str:
    host = urlparse(str(url or "")).netloc
    return host[4:] if host.startswith("www.") else host


def category_link(config: Dict, category: str) -> str:
    slug = CATEGORY_SLUGS.get(category, slugify(category))
    return "../index.html#/muc/%s" % slug


def build_article_page(config: Dict, article: Dict, related: Iterable[Dict]) -> str:
    category = str(article.get("category") or "")
    title = str(article.get("title") or "Bài viết")
    summary = truncate(article.get("summary") or article.get("content") or "", 180)
    canonical = absolute(config, article_href(article)) if config.get("site_url") else ""
    image = image_for(article)
    og_image = absolute(config, image)
    body = sanitize_html(article.get("content", ""))
    tags = [str(tag) for tag in (article.get("tags") or []) if str(tag).strip()]
    source = str(article.get("source_url") or "").strip()

    description = summary or config["description"]
    published = iso_date(article)
    site_name = config["site_name"]

    json_ld = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": title[:110],
        "description": description,
        "image": [og_image] if og_image else [],
        "datePublished": published,
        "dateModified": published,
        "inLanguage": config["language"],
        "articleSection": category,
        "author": {"@type": "Organization", "name": str(article.get("author") or config["author"])},
        "publisher": {
            "@type": "Organization",
            "name": site_name,
        },
    }
    if canonical.startswith(("http://", "https://")):
        json_ld["mainEntityOfPage"] = {"@type": "WebPage", "@id": canonical}
        json_ld["url"] = canonical

    json_ld_text = json.dumps(json_ld, ensure_ascii=False).replace("</", "<\\/")

    tag_links = "".join(
        '<a href="../index.html#/tim-kiem/%s">#%s</a>' % (esc(quote(tag, safe="")), esc(tag)) for tag in tags
    )

    related_html = ""
    related_list = list(related)
    if related_list:
        cards = []
        for item in related_list:
            cards.append(
                '<a class="related-item" href="%s.html">'
                '<img src="%s" alt="%s" loading="lazy" decoding="async">'
                '<div class="body"><h3>%s</h3><div class="meta">%s &middot; %s</div></div>'
                "</a>"
                % (
                    esc(article_slug(item)),
                    esc(image_for(item)),
                    esc(item.get("title") or ""),
                    esc(item.get("title") or ""),
                    esc(display_date(item)),
                    esc(read_time_for(item)),
                )
            )
        related_html = '<section class="related"><h2>Bài liên quan</h2><div class="related-grid">%s</div></section>' % "".join(cards)

    source_html = ""
    if source:
        host = source_host(source) or "nguồn"
        source_html = '<p class="article-source">Nguồn tham khảo: <a href="%s" target="_blank" rel="noopener noreferrer">%s</a></p>' % (
            esc(source),
            esc(host),
        )

    canonical_tag = '<link rel="canonical" href="%s" />' % esc(canonical) if canonical else ""
    og_url = '<meta property="og:url" content="%s" />' % esc(canonical) if canonical else ""
    og_image_tag = '<meta property="og:image" content="%s" />' % esc(og_image) if og_image else ""

    return """<!DOCTYPE html>
<html lang="vi" data-theme="light">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>%(title)s — %(site_name)s</title>
  <meta name="description" content="%(description)s" />
  %(canonical)s
  <meta name="robots" content="index, follow, max-image-preview:large" />
  <meta name="theme-color" content="#0e7aff" />

  <meta property="og:type" content="article" />
  <meta property="og:site_name" content="%(site_name)s" />
  <meta property="og:locale" content="%(locale)s" />
  <meta property="og:title" content="%(og_title)s" />
  <meta property="og:description" content="%(description)s" />
  %(og_url)s
  %(og_image)s
  <meta property="article:section" content="%(category)s" />
  <meta property="article:published_time" content="%(published)s" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="%(og_title)s" />
  <meta name="twitter:description" content="%(description)s" />
  <meta name="twitter:image" content="%(og_image_plain)s" />

  <link rel="icon" href="data:image/svg+xml,%%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%%3E%%3Crect width='100' height='100' rx='22' fill='%%230e7aff'%%3E%%3Ctext x='50' y='68' font-size='44' font-family='Arial' font-weight='900' fill='white' text-anchor='middle'%%3E24%%3C/text%%3E%%3C/svg%%3E">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Archivo:wght@600;700;800;900&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../assets/css/style.css?v=4" />
  <link rel="stylesheet" href="../assets/css/article.css?v=1" />

  <script>
    try {
      var savedTheme = localStorage.getItem("theme");
      document.documentElement.setAttribute("data-theme", savedTheme === "dark" ? "dark" : "light");
    } catch (e) {}
  </script>

  <script type="application/ld+json">%(json_ld)s</script>
</head>
<body class="article-page">

  <a class="skip-link" href="#article-content">Bỏ qua điều hướng, đến nội dung</a>

  <header class="article-header">
    <div class="container">
      <a class="wordmark" href="../index.html">THÔNG TIN <span>24/7</span></a>
      <a class="back-home" href="%(category_link)s">%(category)s &rarr;</a>
      <button class="icon-btn" type="button" onclick="toggleTheme()" aria-label="Đổi giao diện Sáng/Tối">🌓</button>
    </div>
  </header>

  <main class="container article-main" id="article-content">
    <nav class="breadcrumb" aria-label="Đường dẫn">
      <a href="../index.html">Trang chủ</a> &rsaquo;
      <a href="%(category_link)s">%(category)s</a>
    </nav>

    <article>
      <span class="tag" style="--cat:#0e7aff">%(category)s</span>
      <h1 class="article-title">%(title)s</h1>
      <p class="article-meta">Bởi <b>%(author)s</b> &middot; %(date)s &middot; %(read_time)s</p>

      <div class="article-share" aria-label="Chia sẻ bài viết">
        <a id="share-fb" href="https://www.facebook.com/sharer/sharer.php" target="_blank" rel="noopener noreferrer">Facebook</a>
        <a id="share-zalo" href="https://zalo.me/share" target="_blank" rel="noopener noreferrer">Zalo</a>
        <button id="share-copy" type="button">Sao chép liên kết</button>
        <span id="share-status" role="status" style="font-size:13px;align-self:center;color:var(--muted)"></span>
      </div>

      <figure class="article-cover">
        <img src="%(image)s" alt="%(alt)s" width="1200" height="675" fetchpriority="high" />
      </figure>

      <div class="article-body">%(body)s</div>

      %(tags_block)s
      %(source)s
    </article>

    %(related)s
  </main>

  <footer class="article-footer">
    <div class="container">
      <span>© 2026 %(site_name)s — Số liệu thị trường chỉ mang tính tham khảo.</span>
      <a href="../index.html">Về trang chủ &rarr;</a>
    </div>
  </footer>

  <script>
    function toggleTheme() {
      var root = document.documentElement;
      var isLight = root.getAttribute("data-theme") === "light";
      root.setAttribute("data-theme", isLight ? "dark" : "light");
      try { localStorage.setItem("theme", isLight ? "dark" : "light"); } catch (e) {}
    }

    (function () {
      var url = location.href;
      var title = document.title;
      var fb = document.getElementById("share-fb");
      var zalo = document.getElementById("share-zalo");
      var copy = document.getElementById("share-copy");
      var status = document.getElementById("share-status");

      if (fb) fb.href = "https://www.facebook.com/sharer/sharer.php?u=" + encodeURIComponent(url);
      if (zalo) zalo.href = "https://zalo.me/share?u=" + encodeURIComponent(url) + "&title=" + encodeURIComponent(title);
      if (copy) copy.addEventListener("click", function () {
        var done = function () { if (status) status.textContent = "Đã sao chép liên kết ✓"; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(done, function () {});
        } else {
          var input = document.createElement("input");
          input.value = url;
          document.body.appendChild(input);
          input.select();
          try { document.execCommand("copy"); done(); } catch (e) {}
          document.body.removeChild(input);
        }
      });
    })();
  </script>
</body>
</html>
""" % {
        "title": esc(title),
        "og_title": esc(title),
        "site_name": esc(site_name),
        "description": esc(description),
        "canonical": canonical_tag,
        "locale": esc(config["locale"]),
        "og_url": og_url,
        "og_image": og_image_tag,
        "og_image_plain": esc(og_image),
        "category": esc(category),
        "published": esc(published),
        "json_ld": json_ld_text,
        "category_link": esc(category_link(config, category)),
        "author": esc(article.get("author") or config["author"]),
        "date": esc(display_date(article)),
        "read_time": esc(read_time_for(article)),
        "image": esc(image),
        "alt": esc(title),
        "body": body,
        "tags_block": ('<div class="article-tags">%s</div>' % tag_links) if tag_links else "",
        "source": source_html,
        "related": related_html,
    }


def build_feed(config: Dict, articles: List[Dict]) -> str:
    site_name = esc(config["site_name"])
    description = esc(config["description"])
    home = absolute(config, "index.html")
    items = []
    for article in articles[:20]:
        link = absolute(config, article_href(article))
        image = absolute(config, image_for(article))
        items.append(
            "<item>"
            "<title>%s</title>"
            "<link>%s</link>"
            "<guid isPermaLink=\"true\">%s</guid>"
            "<pubDate>%s</pubDate>"
            "<category>%s</category>"
            "<description>%s</description>"
            "%s"
            "</item>"
            % (
                esc(article.get("title") or ""),
                esc(link),
                esc(link),
                esc(rss_date(article)),
                esc(article.get("category") or ""),
                esc(truncate(article.get("summary") or article.get("content") or "", 300)),
                '<enclosure url="%s" type="image/jpeg" />' % esc(image) if image else "",
            )
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "<channel>\n"
        "<title>%s</title>\n"
        "<link>%s</link>\n"
        "<description>%s</description>\n"
        "<language>vi-vn</language>\n"
        "<lastBuildDate>%s</lastBuildDate>\n"
        '%s\n'
        "%s\n"
        "</channel>\n"
        "</rss>\n"
        % (
            site_name,
            esc(home),
            description,
            esc(datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S %z")),
            '<atom:link href="%s" rel="self" type="application/rss+xml" />' % esc(absolute(config, "feed.xml")),
            "\n".join(items),
        )
    )


def build_sitemap(config: Dict, articles: List[Dict]) -> Optional[str]:
    if not config.get("site_url"):
        return None
    urls = [
        '<url><loc>%s</loc><changefreq>daily</changefreq><priority>1.0</priority></url>'
        % esc(absolute(config, "index.html"))
    ]
    for article in articles:
        urls.append(
            "<url><loc>%s</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>"
            % (esc(absolute(config, article_href(article))), esc(str(article.get("date") or "")[:10]))
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "%s\n"
        "</urlset>\n" % "\n".join(urls)
    )


def build_robots(config: Dict) -> str:
    lines = ["User-agent: *", "Allow: /"]
    if config.get("site_url"):
        lines += ["", "Sitemap: %s" % absolute(config, "sitemap.xml")]
    return "\n".join(lines) + "\n"


def build_404(config: Dict) -> str:
    """Trang 404 dùng đường dẫn tương đối để chạy được cả khi mở file trực tiếp
    và khi site nằm trong thư mục con (ví dụ GitHub Pages /repo/)."""
    site_name = esc(config["site_name"])
    return """<!DOCTYPE html>
<html lang="vi" data-theme="light">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Không tìm thấy trang — %(site)s</title>
  <meta name="robots" content="noindex" />
  <link rel="icon" href="data:image/svg+xml,%%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%%3E%%3Crect width='100' height='100' rx='22' fill='%%230e7aff'%%3E%%3Ctext x='50' y='68' font-size='44' font-family='Arial' font-weight='900' fill='white' text-anchor='middle'%%3E24%%3C/text%%3E%%3C/svg%%3E">
  <link rel="stylesheet" href="assets/css/style.css?v=4" />
</head>
<body>
  <main class="container" style="padding:80px 20px;text-align:center">
    <p style="font-family:var(--font-head);font-size:80px;font-weight:900;margin:0;color:var(--accent)">404</p>
    <h1 style="font-size:26px;margin:10px 0 12px">Không tìm thấy trang này</h1>
    <p style="color:var(--muted);margin:0 0 24px">Bài viết có thể đã được chuyển hoặc đường dẫn không đúng.</p>
    <a class="btn btn-primary" href="index.html">Về trang chủ</a>
  </main>
</body>
</html>
""" % {"site": site_name}


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    os.replace(tmp, path)


def main() -> int:
    config = load_config()

    if not ARTICLES_FILE.exists():
        print("[LỖI] Không tìm thấy %s" % ARTICLES_FILE)
        return 1

    try:
        with open(ARTICLES_FILE, "r", encoding="utf-8") as handle:
            articles = json.load(handle)
    except json.JSONDecodeError as exc:
        print("[LỖI] articles.json không hợp lệ: %s" % exc)
        return 1

    if not isinstance(articles, list) or not articles:
        print("[LỖI] articles.json phải là mảng và có ít nhất 1 bài.")
        return 1

    valid = [item for item in articles if isinstance(item, dict) and item.get("title")]
    if not valid:
        print("[LỖI] Không có bài viết hợp lệ.")
        return 1

    slugs = [article_slug(item) for item in valid]
    duplicates = {slug for slug in slugs if slugs.count(slug) > 1}
    if duplicates:
        print("[LỖI] Trùng slug bài viết: %s" % ", ".join(sorted(duplicates)))
        return 1

    valid.sort(key=lambda item: str(item.get("date") or ""), reverse=True)

    if not config.get("site_url"):
        print("[CẢNH BÁO] site.config.json chưa có site_url → canonical/OG/sitemap sẽ dùng đường dẫn tương đối.")
        print("           Điền site_url (vd: https://thongtin247.vn) trước khi deploy để chia sẻ Facebook hiển thị đúng.")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for article in valid:
        category = str(article.get("category") or "")
        related = [
            item for item in valid
            if item is not article and item.get("category") == category
        ][:3]
        if len(related) < 3:
            extra = [
                item for item in valid
                if item is not article and item not in related
            ][: 3 - len(related)]
            related += extra

        page = build_article_page(config, article, related)
        output = OUT_DIR / ("%s.html" % article_slug(article))
        write_text(output, page)
        print("  ✓ %s" % output.relative_to(ROOT))

    write_text(ROOT / "feed.xml", build_feed(config, valid))
    print("  ✓ feed.xml")

    sitemap = build_sitemap(config, valid)
    if sitemap:
        write_text(ROOT / "sitemap.xml", sitemap)
        print("  ✓ sitemap.xml")

    write_text(ROOT / "robots.txt", build_robots(config))
    print("  ✓ robots.txt")

    write_text(ROOT / "404.html", build_404(config))
    print("  ✓ 404.html")

    print("\nHoàn tất: %d trang bài viết." % len(valid))
    return 0


if __name__ == "__main__":
    sys.exit(main())
