#!/usr/bin/env python3
"""
Cập nhật data/indices.json bằng bảng giá công khai trên webgia.com
(webgia.com không có RSS nên đọc bảng HTML; robots.txt của trang cho phép).

Lấy được: Vàng SJC, vàng thế giới (XAU/USD), dầu WTI, dầu Brent, Bitcoin,
tỷ giá USD/VND (Vietcombank bán ra) và xăng E10 RON 95 (Petrolimex vùng 1).
VN-Index không có trên webgia → giữ nguyên, cập nhật tay như cũ.

- Mỗi chỉ số đọc độc lập: lỗi hoặc số ngoài khoảng hợp lý → giữ nguyên giá cũ.
- Chỉ số webgia không ghi mức thay đổi (SJC, USD/VND, xăng) được so với giá
  ngày hôm trước đã lưu trong trường `_baseline`. Chưa có giá hôm trước → `flat`
  (hiện "—", không mũi tên) thay vì đoán tăng/giảm.

Chạy: python scripts/fetch_webgia.py
"""
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from data_io import DATA_DIR, load_json, atomic_write_json

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

INDICES_FILE = DATA_DIR / "indices.json"
BASE = "https://webgia.com/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; WebThongTin/1.0; price reader)"}
VN_TZ = timezone(timedelta(hours=7))
SOURCE = "webgia.com"

# Khoảng giá hợp lý để chặn số đọc nhầm (đơn vị như trong ghi chú từng mục)
SANE = {
    "gold_sjc": (50, 500),          # triệu đồng / lượng
    "gold_xau": (1000, 10000),      # USD / ounce
    "oil_wti": (20, 300),           # USD / thùng
    "oil_brent": (20, 300),
    "btc_usd": (1000, 1000000),     # USD
    "usd_vnd": (15000, 40000),      # đồng
    "xang_ron95": (10000, 50000),   # đồng / lít
}

NEW_ITEMS = {
    "xang_ron95": {"id": "xang_ron95", "name": "Xăng RON 95", "symbol": "E10 RON95",
                   "unit": "đ/lít", "category": "Năng lượng"},
}


# ---------- Định dạng số ----------

def vn_number(text: str) -> float:
    """'13.550.000' → 13550000 ; '25.840,00' → 25840.0 (kiểu Việt Nam)."""
    cleaned = re.sub(r"[^\d.,\-+]", "", text)
    return float(cleaned.replace(".", "").replace(",", "."))


def en_number(text: str) -> float:
    """'$3,657.61' → 3657.61 ; '-1.51%' → -1.51 (kiểu quốc tế)."""
    cleaned = re.sub(r"[^\d.,\-+]", "", text)
    return float(cleaned.replace(",", ""))


def fmt_vn(value: float, decimals: int = 0) -> str:
    text = f"{value:,.{decimals}f}"  # 3,657.61
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_signed(value: float, decimals: int, suffix: str = "") -> str:
    sign = "+" if value > 0 else ("-" if value < 0 else "")
    return f"{sign}{fmt_vn(abs(value), decimals)}{suffix}"


# ---------- Đọc trang ----------

def get_soup(path: str) -> BeautifulSoup:
    resp = requests.get(BASE + path, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    return BeautifulSoup(resp.content, "html.parser")


def rows_of(table):
    for tr in table.find_all("tr"):
        yield [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]


def table_after(soup: BeautifulSoup, title: str):
    """Bảng có tiêu đề chứa `title` (vd 'Giá vàng thế giới')."""
    for table in soup.find_all("table"):
        if title.lower() in table.get_text(" ", strip=True).lower():
            return table
    raise ValueError(f"không thấy bảng '{title}'")


def world_quote(soup: BeautifulSoup, title: str, label: str = ""):
    """Trả về (giá, mức đổi, % đổi) cho vàng thế giới / dầu WTI / Brent."""
    for cells in rows_of(table_after(soup, title)):
        if label and (not cells or cells[0].strip().lower() != label.lower()):
            continue
        values = [c for c in cells if re.search(r"\d", c)]
        if len(values) >= 3:
            return en_number(values[0]), en_number(values[1]), en_number(values[2])
    raise ValueError(f"không đọc được {title} {label}".strip())


def parse_all():
    """Đọc các trang webgia; trả về {id: (giá, % đổi hoặc None, mức đổi hoặc None)}."""
    results, errors = {}, []

    def attempt(name, func):
        try:
            func()
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    def gold_and_oil():
        soup = get_soup("gia-vang/")
        price, delta, pct = world_quote(soup, "Giá vàng thế giới")
        results["gold_xau"] = (price, pct, delta)
        for item_id, label in (("oil_wti", "WTI"), ("oil_brent", "Brent")):
            price, delta, pct = world_quote(soup, "Giá dầu thô thế giới", label)
            # webgia đôi khi bỏ dấu + ở cột %, lấy dấu theo cột mức đổi
            results[item_id] = (price, abs(pct) if delta >= 0 else -abs(pct), delta)

    def sjc():
        soup = get_soup("gia-vang/sjc/")
        for cells in rows_of(soup.find("table")):
            text = " ".join(cells)
            if "SJC" in text and re.search(r"1\s*L", text):
                numbers = [vn_number(c) for c in cells if re.fullmatch(r"[\d.]{7,}", c)]
                if len(numbers) >= 2:
                    results["gold_sjc"] = (numbers[-1] * 10 / 1_000_000, None, None)  # bán ra, đồng/chỉ → triệu/lượng
                    return
        raise ValueError("không thấy dòng Vàng SJC 1L")

    def usd():
        soup = get_soup("ty-gia/vietcombank/")
        table = soup.find("table")
        header = next(rows_of(table))
        sell_col = next(i for i, h in enumerate(header) if "bán" in h.lower())
        for cells in rows_of(table):
            if cells and cells[0] == "USD":
                results["usd_vnd"] = (vn_number(cells[sell_col]), None, None)
                return
        raise ValueError("không thấy dòng USD")

    def btc():
        soup = get_soup("tien-ao/")
        for cells in rows_of(soup.find("table")):
            if any(re.search(r"\bBTC\b", c) for c in cells[:3]):
                values = [c for c in cells[2:] if re.search(r"\d", c)]
                results["btc_usd"] = (en_number(values[0]), en_number(values[1]), None)  # giá, %24h
                return
        raise ValueError("không thấy dòng BTC")

    def fuel():
        soup = get_soup("gia-xang-dau/petrolimex/")
        rows = [cells for cells in rows_of(soup.find("table")) if cells and "RON 95" in cells[0]]
        pick = next((r for r in rows if re.search(r"mức\s*3", r[0])), rows[0] if rows else None)
        if not pick:
            raise ValueError("không thấy dòng RON 95")
        results["xang_ron95"] = (vn_number(pick[1]), None, None)  # vùng 1

    for name, func in (("vàng & dầu", gold_and_oil), ("SJC", sjc), ("USD/VND", usd),
                       ("Bitcoin", btc), ("xăng", fuel)):
        attempt(name, func)
    return results, errors


# ---------- Ghi vào indices.json ----------

def day_change(item: dict, value: float, today: str):
    """So với giá của ngày gần nhất trước hôm nay (lưu trong _baseline)."""
    base = item.get("_baseline") or {}
    prev = base.get("prev_value")
    if base.get("date") and base["date"] != today:
        prev = base.get("value")
    item["_baseline"] = {"date": today, "value": value, "prev_value": prev}
    return None if prev is None else value - prev


def apply(item: dict, item_id: str, value: float, pct, delta, today: str) -> None:
    if item_id == "gold_sjc":
        item["price"] = fmt_vn(value, 1) + " Tr"
    elif item_id == "gold_xau":
        item["price"] = "$" + fmt_vn(value, 2)
    elif item_id in ("oil_wti", "oil_brent"):
        item["price"] = "$" + fmt_vn(value, 2)
    elif item_id == "btc_usd":
        item["price"] = "$" + fmt_vn(value, 0)
    else:  # usd_vnd, xang_ron95
        item["price"] = fmt_vn(value, 0)

    item.pop("flat", None)
    if pct is not None:
        item["change"] = fmt_signed(pct, 2, "%")
        item["is_up"] = pct >= 0
        if pct == 0:
            item["flat"] = True
    else:
        diff = day_change(item, value, today)
        if diff is None or abs(diff) < 1e-9:
            item["change"] = "—" if diff is None else "0"
            item["is_up"] = True
            item["flat"] = True
        else:
            decimals, suffix = (1, " Tr") if item_id == "gold_sjc" else (0, "")
            item["change"] = fmt_signed(diff, decimals, suffix)
            item["is_up"] = diff > 0
    item["source"] = SOURCE


def main() -> int:
    data = load_json(INDICES_FILE, None)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        print(f"❌ Không đọc được {INDICES_FILE}")
        return 1

    results, errors = parse_all()
    for err in errors:
        print(f"  ⚠ {err}")

    now = datetime.now(VN_TZ)
    today, stamp = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d %H:%M:%S")
    items = data["items"]
    by_id = {it.get("id"): it for it in items}

    updated = 0
    for item_id, (value, pct, delta) in results.items():
        low, high = SANE[item_id]
        if not (low <= value <= high):
            print(f"  ⚠ {item_id}: {value} ngoài khoảng hợp lý {low}–{high} → giữ giá cũ")
            continue
        item = by_id.get(item_id)
        if item is None:
            item = dict(NEW_ITEMS[item_id])
            after = next((i for i, it in enumerate(items) if it.get("id") == "oil_wti"), len(items) - 1)
            items.insert(after + 1, item)
            by_id[item_id] = item
        apply(item, item_id, value, pct, delta, today)
        item["updated_at"] = stamp
        updated += 1
        print(f"  ✓ {item['name']}: {item['price']} ({item['change']})")

    if not updated:
        print("❌ Không cập nhật được chỉ số nào — giữ nguyên indices.json.")
        return 1

    data["updated_at"] = stamp
    atomic_write_json(INDICES_FILE, data)
    print(f"Hoàn tất: {updated} chỉ số từ {SOURCE}" + (f", {len(errors)} lỗi" if errors else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
