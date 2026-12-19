/* ============================================================
   WEB THÔNG TIN 24/7 — logic giao diện
   - Đọc dữ liệu từ data/*.json (không cache) và render
   - Điều hướng bằng hash: #/muc/<slug>, #/tim-kiem/<từ khóa>
   - Bài viết mở bằng trang tĩnh bai/<slug>.html để share/SEO
   ============================================================ */

const CATEGORIES = ["Trang chủ", "Công nghệ", "AI", "Du lịch", "Tài chính", "Trending"];

const CAT_SLUGS = {
  "Công nghệ": "cong-nghe",
  "AI": "ai",
  "Du lịch": "du-lich",
  "Tài chính": "tai-chinh",
  "Trending": "trending"
};

const SLUG_CATS = {};
Object.keys(CAT_SLUGS).forEach(function (cat) { SLUG_CATS[CAT_SLUGS[cat]] = cat; });

const CAT_PALETTE = ["#0e7aff", "#7c3aed", "#16a34a", "#dc2626", "#ea580c", "#0891b2", "#db2777", "#4f46e5", "#ca8a04", "#0d9488"];

// Điền URL Formspree/API nếu có dịch vụ nhận email; để trống = chế độ demo
const NEWSLETTER_ENDPOINT = "";

const state = {
  currentCategory: "Trang chủ",
  searchQuery: "",
  indices: { updated_at: "", items: [] },
  trending: { updated_at: "", trends: [] },
  articles: [],
  newsFeed: { updated_at: "", items: [] },
  loadWarning: ""
};

let lastFocusedElement = null;
let searchTimer = null;

/* ---------- Tiện ích ---------- */

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
  });
}

function fold(value) {
  return String(value == null ? "" : value)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase();
}

function slugify(value) {
  return fold(value)
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "") || "bai-viet";
}

function catSlug(cat) {
  return CAT_SLUGS[cat] || slugify(cat);
}

function articleUrl(article) {
  return "bai/" + slugify(article.id || article.title) + ".html";
}

function stripHTML(value) {
  return String(value == null ? "" : value).replace(/<[^>]*>/g, " ");
}

function formatDate(value) {
  const raw = String(value || "").trim();
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return raw;
  return m[3] + "/" + m[2] + "/" + m[1];
}

function formatDateTime(value) {
  const raw = String(value || "").trim();
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/);
  if (!m) return formatDate(raw);
  return m[3] + "/" + m[2] + "/" + m[1] + " " + m[4] + ":" + m[5];
}

function catColor(cat) {
  const s = String(cat || "");
  let hash = 0;
  for (let i = 0; i < s.length; i++) hash = (hash * 31 + s.charCodeAt(i)) >>> 0;
  return CAT_PALETTE[hash % CAT_PALETTE.length];
}

function imageOf(article) {
  if (article && article.image_url) return article.image_url;
  const seed = (article && (article.id || article.title)) || "article";
  return "https://picsum.photos/seed/" + encodeURIComponent(seed) + "/1200/675";
}

function tagHTML(cat) {
  return '<span class="tag" style="--cat:' + catColor(cat) + '">' + esc(cat) + "</span>";
}

/* ---------- Tải dữ liệu ---------- */

async function fetchJSON(url) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error(url + " → HTTP " + response.status);
  return response.json();
}

function prepareArticles(articles) {
  if (!Array.isArray(articles)) return [];
  return articles
    .filter(function (a) { return a && (a.id || a.title); })
    .map(function (a) {
      a._haystack = fold([
        a.title,
        a.summary,
        (a.tags || []).join(" "),
        stripHTML(a.content)
      ].join(" "));
      return a;
    });
}

function withNotice(html) {
  if (!state.loadWarning) return html;
  return '<div class="notice">' + esc(state.loadWarning) + "</div>" + html;
}

/* ---------- Khởi tạo ---------- */

async function initApp() {
  initTheme();
  renderNav();

  const results = await Promise.allSettled([
    fetchJSON("data/indices.json"),
    fetchJSON("data/trending.json"),
    fetchJSON("data/articles.json"),
    fetchJSON("data/news_feed.json")
  ]);

  const failed = [];

  if (results[0].status === "fulfilled" && results[0].value && Array.isArray(results[0].value.items)) {
    state.indices = results[0].value;
  } else {
    failed.push("chỉ số");
  }

  if (results[1].status === "fulfilled" && results[1].value && Array.isArray(results[1].value.trends)) {
    state.trending = results[1].value;
  } else {
    failed.push("xu hướng");
  }

  if (results[2].status === "fulfilled") {
    state.articles = prepareArticles(results[2].value);
  } else {
    failed.push("bài viết");
  }

  // Tin nhanh RSS là tùy chọn: thiếu file thì chỉ ẩn khối, không báo lỗi
  if (results[3].status === "fulfilled" && results[3].value && Array.isArray(results[3].value.items)) {
    state.newsFeed = results[3].value;
  }

  if (failed.length) {
    state.loadWarning = "Không tải được dữ liệu: " + failed.join(", ") + ". Hãy kiểm tra file JSON và chạy web qua local server.";
  }

  renderTicker();
  applyRoute(false);

  window.addEventListener("hashchange", function () { applyRoute(true); });

  // Tự làm mới bảng chỉ số mỗi 5 phút (không render lại cả trang)
  window.setInterval(refreshIndices, 5 * 60 * 1000);
}

async function refreshIndices() {
  try {
    const data = await fetchJSON("data/indices.json");
    if (!data || !Array.isArray(data.items)) return;
    state.indices = data;
    renderTicker();
    const modal = document.getElementById("indices-modal");
    if (modal && !modal.hasAttribute("hidden")) renderIndicesTable();
  } catch (err) {
    console.warn("Không làm mới được bảng chỉ số:", err);
  }
}

/* ---------- Dark / Light Mode ---------- */

function initTheme() {
  let saved = null;
  try { saved = localStorage.getItem("theme"); } catch (e) {}
  document.documentElement.setAttribute("data-theme", saved === "dark" ? "dark" : "light");
}

function toggleTheme() {
  const isLight = document.documentElement.getAttribute("data-theme") === "light";
  document.documentElement.setAttribute("data-theme", isLight ? "dark" : "light");
  try { localStorage.setItem("theme", isLight ? "dark" : "light"); } catch (e) {}
}

/* ---------- Điều hướng bằng hash ---------- */

function routeFromHash() {
  const raw = location.hash || "";
  let match = raw.match(/^#\/muc\/([^/?#]+)/);
  if (match) {
    const cat = SLUG_CATS[decodeURIComponent(match[1])];
    if (cat) return { type: "category", category: cat };
  }
  match = raw.match(/^#\/tim-kiem\/(.*)$/);
  if (match) {
    return { type: "search", query: decodeURIComponent(match[1]) };
  }
  return { type: "home" };
}

function applyRoute(scrollToTop) {
  const route = routeFromHash();
  const searchInput = document.getElementById("search-input");

  if (route.type === "category") {
    state.currentCategory = route.category;
    state.searchQuery = "";
    if (searchInput) searchInput.value = "";
  } else if (route.type === "search") {
    state.searchQuery = route.query.trim();
    if (searchInput) searchInput.value = route.query;
  } else {
    state.currentCategory = "Trang chủ";
    state.searchQuery = "";
    if (searchInput) searchInput.value = "";
  }

  renderNav();
  renderMainContent();

  if (scrollToTop) {
    const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  }
}

function navigate(hash) {
  if (location.hash === hash) {
    applyRoute(false);
  } else {
    location.hash = hash;
  }
}

function renderNav() {
  const nav = document.getElementById("category-nav");
  nav.innerHTML = CATEGORIES.map(function (cat) {
    const href = cat === "Trang chủ" ? "#/" : "#/muc/" + catSlug(cat);
    const active = !state.searchQuery && state.currentCategory === cat ? " active" : "";
    const current = active ? ' aria-current="page"' : "";
    return '<a href="' + esc(href) + '" class="nav-link' + active + '"' + current + ">" + esc(cat) + "</a>";
  }).join("");
}

function handleSearch(value) {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(function () {
    const query = String(value || "").trim();
    state.searchQuery = query;

    const fallback = state.currentCategory === "Trang chủ"
      ? "#/"
      : "#/muc/" + catSlug(state.currentCategory);
    const target = query ? "#/tim-kiem/" + encodeURIComponent(query) : fallback;

    // replaceState để không tạo vô số bước lịch sử khi gõ
    if (location.hash !== target) {
      try { history.replaceState(null, "", target); } catch (e) {}
    }

    renderNav();
    renderMainContent();
  }, 180);
}

/* ---------- Ticker chỉ số ---------- */

function renderTicker() {
  const items = state.indices.items || [];
  const container = document.getElementById("indices-ticker");
  if (!container) return;

  if (!items.length) {
    container.innerHTML = '<span class="ticker-item">Đang cập nhật chỉ số thị trường…</span>';
    return;
  }

  const html = items.map(function (item) {
    // flat = chưa có dữ liệu so sánh (hoặc không đổi) → không vẽ mũi tên
    const cls = item.flat ? "flat" : (item.is_up ? "up" : "down");
    const arrow = item.flat ? "" : (item.is_up ? "▲" : "▼");
    const unit = item.unit ? " " + esc(item.unit) : "";
    return '<span class="ticker-item">' +
      '<span class="t-name">' + esc(item.name) + ":</span>" +
      "<b>" + esc(item.price) + unit + "</b>" +
      '<span class="' + cls + '">' + arrow + " " + esc(item.change) + "</span>" +
      "</span>";
  }).join('<span class="ticker-sep">|</span>');

  // Bản sao chỉ để nối vòng marquee, ẩn với trình đọc màn hình
  container.innerHTML = html +
    '<span class="ticker-sep" aria-hidden="true">|</span>' +
    '<span class="ticker-dup" aria-hidden="true">' + html + "</span>";
}

function toggleTicker(button) {
  const marquee = document.getElementById("indices-ticker");
  if (!marquee) return;
  const paused = marquee.classList.toggle("paused");
  button.textContent = paused ? "▶" : "⏸";
  button.setAttribute("aria-pressed", String(paused));
  button.setAttribute("aria-label", paused ? "Tiếp tục chạy chỉ số" : "Tạm dừng chạy chỉ số");
}

/* ---------- Render nội dung chính ---------- */

function renderMainContent() {
  const container = document.getElementById("app-content");

  if (state.searchQuery) {
    const query = fold(state.searchQuery);
    const filtered = state.articles.filter(function (a) {
      return (a._haystack || "").indexOf(query) !== -1;
    });

    const status = document.getElementById("search-status");
    if (status) status.textContent = filtered.length + " kết quả cho " + state.searchQuery;

    container.innerHTML = withNotice(
      '<div class="section-head"><h2>Kết quả tìm kiếm cho “' + esc(state.searchQuery) + '” (' + filtered.length + ')</h2><span class="rule"></span></div>' +
      '<div class="grid-list">' +
      (filtered.map(renderArticleCard).join("") || '<div class="empty">Không tìm thấy bài viết phù hợp. Hãy thử từ khóa khác.</div>') +
      "</div>"
    );
    return;
  }

  if (state.currentCategory === "Trang chủ") {
    renderHome(container);
    return;
  }

  const catArticles = state.articles.filter(function (a) { return a.category === state.currentCategory; });
  const trendBoard = state.currentCategory === "Trending" ? renderTrendingFullBoard() : "";

  container.innerHTML = withNotice(
    '<div class="section-head"><h2>' + esc(state.currentCategory) + "</h2><span class='rule'></span></div>" +
    '<p style="color:var(--muted);font-size:14px;margin:-8px 0 18px">Cập nhật tin tức và phân tích chuyên sâu mới nhất về ' + esc(state.currentCategory) + ".</p>" +
    trendBoard +
    '<div class="grid-list">' +
    (catArticles.map(renderArticleCard).join("") || '<div class="empty">Chưa có bài viết trong chuyên mục này.</div>') +
    "</div>" +
    renderFeedSection(state.currentCategory)
  );
}

function renderHome(container) {
  if (!state.articles.length) {
    container.innerHTML = withNotice('<div class="empty">Chưa có bài viết nào. Hãy thêm bài vào <code>data/articles.json</code>.</div>');
    return;
  }

  const heroArticle = state.articles.find(function (a) { return a.featured; }) || state.articles[0];
  const heroId = heroArticle && heroArticle.id;
  const latest = state.articles.filter(function (a) { return a.id !== heroId; });

  const categoryRows = ["Công nghệ", "AI", "Du lịch", "Tài chính", "Trending"].map(function (cat) {
    const list = state.articles.filter(function (a) {
      return a.category === cat && a.id !== heroId;
    }).slice(0, 3);
    if (!list.length) return "";
    return '<div class="cat-row">' +
      '<div class="row-head"><h2>' + esc(cat) + "</h2>" +
      '<a href="#/muc/' + catSlug(cat) + '">Xem tất cả &rarr;</a></div>' +
      '<div class="cards">' + list.map(renderArticleCard).join("") + "</div>" +
      "</div>";
  }).join("");

  container.innerHTML = withNotice(
    (heroArticle ? '<div class="hero">' + renderHeroMedia(heroArticle) + "</div>" : "") +
    '<div class="layout">' +
      '<div class="main-col">' +
        '<div class="section-head"><h2>Mới nhất</h2><span class="rule"></span></div>' +
        '<div class="grid-list">' +
        (latest.map(renderArticleCard).join("") || '<div class="empty">Hero là bài mới nhất hiện có.</div>') +
        "</div>" +
      "</div>" +
      renderSidebar() +
    "</div>" +
    '<div class="category-rows">' + categoryRows + "</div>"
  );
}

function renderHeroMedia(article) {
  const href = articleUrl(article);
  return '<a class="media" href="' + esc(href) + '" aria-label="Đọc bài: ' + esc(article.title) + '">' +
    '<img src="' + esc(imageOf(article)) + '" alt="' + esc(article.title) + '">' +
    "</a>" +
    '<div class="body">' +
      tagHTML(article.category) +
      '<h2><a href="' + esc(href) + '">' + esc(article.title) + "</a></h2>" +
      (article.summary ? '<p class="summary">' + esc(article.summary) + "</p>" : "") +
      '<div class="meta">' + esc(article.author || "") + " &middot; " + esc(formatDate(article.date)) + " &middot; " + esc(article.read_time || "") + "</div>" +
    "</div>";
}

function renderArticleCard(article) {
  const href = articleUrl(article);
  return '<a class="card" href="' + esc(href) + '" aria-label="Đọc bài: ' + esc(article.title) + '">' +
    '<div class="media"><img src="' + esc(imageOf(article)) + '" alt="' + esc(article.title) + '" loading="lazy" decoding="async"></div>' +
    '<div class="body">' +
      tagHTML(article.category) +
      "<h3>" + esc(article.title) + "</h3>" +
      (article.summary ? '<p class="summary">' + esc(article.summary) + "</p>" : "") +
      '<div class="meta">' + esc(formatDate(article.date)) + " &middot; " + esc(article.read_time || "") + "</div>" +
    "</div>" +
  "</a>";
}

function renderSidebar() {
  const trending = (state.trending.trends || []).slice(0, 5).map(function (t) {
    return '<div class="trend-item">' +
      '<span class="trend-num">' + esc(t.rank) + "</span>" +
      "<div>" +
        "<h4>" + esc(t.hashtag) + "</h4>" +
        '<span class="growth">' + esc(t.growth) + "</span> &middot; " +
        '<span class="meta">' + esc(t.platform) + " &bull; " + esc(t.views) + "</span>" +
      "</div>" +
    "</div>";
  }).join("");

  const counts = {};
  state.articles.forEach(function (a) { counts[a.category] = (counts[a.category] || 0) + 1; });
  const cats = ["Công nghệ", "AI", "Du lịch", "Tài chính", "Trending"].map(function (c) {
    return '<a class="cat-item" href="#/muc/' + catSlug(c) + '">' +
      "<span>" + esc(c) + "</span><span class='cat-count'>" + (counts[c] || 0) + "</span></a>";
  }).join("");

  return '<aside class="sidebar">' +
    '<div class="widget newsletter">' +
      "<h3>Bản tin buổi sáng</h3>" +
      "<p>Nhận những tin tức đáng chú ý nhất mỗi sáng trong hộp thư của bạn.</p>" +
      '<form class="newsletter-form" id="newsletter-form" onsubmit="return submitNewsletter(event)">' +
        '<label class="sr-only" for="newsletter-email">Địa chỉ email</label>' +
        '<input id="newsletter-email" name="email" type="email" placeholder="Địa chỉ email của bạn" autocomplete="email" required>' +
        '<button class="btn" type="submit">Đăng ký miễn phí</button>' +
      "</form>" +
    "</div>" +
    '<div class="widget"><h3>🔥 Đang được quan tâm</h3><div class="trend-list">' +
      (trending || '<p class="meta">Đang cập nhật xu hướng.</p>') +
    "</div></div>" +
    renderFeedWidget() +
    '<div class="widget"><h3>Chuyên mục</h3><div class="cat-list">' + cats + "</div></div>" +
  "</aside>";
}

/* ---------- Tin nhanh từ RSS (data/news_feed.json) ---------- */

function renderFeedItem(item, showCategory, showExcerpt) {
  // Tin dịch tự động từ nguồn tiếng Anh: gắn nhãn, rê chuột xem tiêu đề gốc
  const lang = item.translated
    ? ' <span class="feed-lang" title="Dịch tự động. Tiêu đề gốc: ' + esc(item.title_original) + '">Bản dịch</span>'
    : "";
  const link = esc(item.link);
  // Ảnh lấy từ báo gốc; nếu báo chặn hotlink thì ẩn khung ảnh đi
  const thumb = item.image
    ? '<a class="feed-thumb" href="' + link + '" target="_blank" rel="noopener noreferrer" tabindex="-1" aria-hidden="true">' +
        '<img src="' + esc(item.image) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentNode.remove()">' +
      "</a>"
    : "";
  return '<li class="feed-item">' + thumb +
    '<div class="feed-body">' +
      '<a href="' + link + '" target="_blank" rel="noopener noreferrer">' + esc(item.title) + "</a>" +
      '<div class="meta">' +
        (showCategory ? esc(item.category) + " &middot; " : "") +
        esc(item.source) + lang + " &middot; " + esc(formatDateTime(item.published)) +
      "</div>" +
      (showExcerpt && item.excerpt ? '<p class="feed-excerpt">' + esc(item.excerpt) + "</p>" : "") +
    "</div>" +
  "</li>";
}

function renderFeedWidget() {
  const items = (state.newsFeed.items || []).slice().sort(function (a, b) {
    return String(b.published).localeCompare(String(a.published));
  }).slice(0, 8);
  if (!items.length) return "";
  return '<div class="widget"><h3>📰 Tin nhanh từ báo uy tín</h3>' +
    '<ul class="feed-list">' + items.map(function (it) { return renderFeedItem(it, true, false); }).join("") + "</ul>" +
    '<p class="feed-note">Tổng hợp tự động qua RSS lúc ' + esc(formatDateTime(state.newsFeed.updated_at)) + ". Bấm tiêu đề để đọc tại trang gốc.</p>" +
  "</div>";
}

function renderFeedSection(category) {
  const items = (state.newsFeed.items || []).filter(function (it) { return it.category === category; });
  if (!items.length) return "";
  return '<section class="feed-section">' +
    '<div class="section-head"><h2>Tin nhanh ' + esc(category) + " từ nguồn uy tín</h2><span class='rule'></span></div>" +
    '<ul class="feed-list feed-grid">' +
      items.map(function (it) { return renderFeedItem(it, false, true); }).join("") +
    "</ul>" +
    '<p class="feed-note">Tiêu đề và trích đoạn thuộc về các báo nguồn; cập nhật lúc ' + esc(formatDateTime(state.newsFeed.updated_at)) + ".</p>" +
  "</section>";
}

function renderTrendingFullBoard() {
  const trends = state.trending.trends || [];
  if (!trends.length) return "";
  return '<div class="trend-board">' +
    "<h2>Bảng xếp hạng tìm kiếm TikTok &amp; mạng xã hội (" + esc(state.trending.updated_at) + ")</h2>" +
    '<div class="grid">' +
    trends.map(function (t) {
      return '<div class="trend-cell">' +
        '<div class="rank">' + esc(t.rank) + "</div>" +
        "<div>" +
          "<h4>" + esc(t.hashtag) + ' <span class="growth">' + esc(t.growth) + "</span></h4>" +
          '<p class="summary">' + esc(t.summary) + "</p>" +
          '<div class="meta">' + esc(t.platform) + " &bull; " + esc(t.views) + "</div>" +
        "</div>" +
      "</div>";
    }).join("") +
    "</div></div>";
}

async function submitNewsletter(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const emailInput = form.querySelector('input[type="email"]');
  const email = emailInput ? emailInput.value.trim() : "";

  if (!email) return false;

  if (!NEWSLETTER_ENDPOINT) {
    form.innerHTML = '<p style="margin:0;font-size:14px">Cảm ơn bạn! Bản demo chưa gửi email — cần nối dịch vụ nhận tin để hoạt động thật.</p>';
    return false;
  }

  try {
    const response = await fetch(NEWSLETTER_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify({ email: email })
    });
    if (!response.ok) throw new Error("HTTP " + response.status);
    form.innerHTML = '<p style="margin:0;font-size:14px;font-weight:700">Đã đăng ký thành công ✓</p>';
  } catch (err) {
    const note = document.createElement("p");
    note.style.cssText = "margin:8px 0 0;font-size:13px;color:#ffe08a";
    note.textContent = "Chưa gửi được, bạn thử lại sau nhé.";
    form.appendChild(note);
  }
  return false;
}

/* ---------- Modal bảng giá ---------- */

function renderIndicesTable() {
  const rows = (state.indices.items || []).map(function (i) {
    const cls = i.flat ? "idx-flat" : (i.is_up ? "idx-up" : "idx-down");
    const arrow = i.flat ? "" : (i.is_up ? "▲" : "▼");
    const unit = i.unit ? " <span style='color:var(--muted);font-size:12px'>" + esc(i.unit) + "</span>" : "";
    const origin = i.updated_at
      ? "<br><span style='color:var(--muted);font-size:11.5px'>" + (i.source ? "Nguồn: " + esc(i.source) + " · " : "Cập nhật tay · ") + esc(formatDateTime(i.updated_at)) + "</span>"
      : "";
    return "<tr>" +
      "<td><b>" + esc(i.name) + "</b> <span style='color:var(--muted);font-size:12px'>(" + esc(i.symbol) + ")</span>" + origin + "</td>" +
      "<td style='color:var(--muted)'>" + esc(i.category) + "</td>" +
      '<td class="r"><b>' + esc(i.price) + "</b>" + unit + "</td>" +
      '<td class="r ' + cls + '">' + arrow + " " + esc(i.change) + "</td>" +
    "</tr>";
  }).join("");

  document.getElementById("indices-table-container").innerHTML =
    '<table class="idx-table"><thead><tr>' +
    "<th>Chỉ số</th><th>Nhóm</th><th class='r'>Giá hiện tại</th><th class='r'>Biến động 24h</th>" +
    "</tr></thead><tbody>" + (rows || "<tr><td colspan='4'>Đang cập nhật dữ liệu.</td></tr>") + "</tbody></table>";
}

function openIndicesModal() {
  document.getElementById("indices-updated-at").textContent =
    "Cập nhật lần cuối: " + (formatDateTime(state.indices.updated_at) || "chưa rõ");
  renderIndicesTable();
  openModal(document.getElementById("indices-modal"));
}

function closeIndicesModal() {
  closeModal(document.getElementById("indices-modal"));
}

function openModal(modal) {
  if (!modal) return;
  lastFocusedElement = document.activeElement;
  modal.removeAttribute("hidden");
  document.body.style.overflow = "hidden";
  const focusTarget = modal.querySelector(".modal-close") || modal.querySelector("button");
  if (focusTarget) focusTarget.focus();
}

function closeModal(modal) {
  if (!modal) return;
  modal.setAttribute("hidden", "");
  document.body.style.overflow = "";
  if (lastFocusedElement && typeof lastFocusedElement.focus === "function") {
    lastFocusedElement.focus();
  }
}

document.addEventListener("keydown", function (event) {
  const openModalEl = Array.prototype.slice.call(document.querySelectorAll(".modal:not([hidden])")).pop();

  if (event.key === "Escape") {
    document.querySelectorAll(".modal:not([hidden])").forEach(function (modal) {
      modal.setAttribute("hidden", "");
    });
    document.body.style.overflow = "";
    return;
  }

  if (event.key === "Tab" && openModalEl) {
    const focusable = openModalEl.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
});

initApp();
