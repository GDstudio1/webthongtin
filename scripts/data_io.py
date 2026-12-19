"""Tiện ích đọc/ghi JSON an toàn cho thư mục data/."""
from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def fold(value: str) -> str:
    value = unicodedata.normalize("NFD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return value.replace("đ", "d").replace("Đ", "D").lower()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", fold(value)).strip("-")
    return slug or "bai-viet"


def load_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def backup_json(path: Path, keep: int = 5) -> Optional[Path]:
    """Sao lưu file JSON vào data/backups/ trước khi ghi đè."""
    path = Path(path)
    if not path.exists():
        return None

    backup_dir = DATA_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / ("%s.%s.json" % (path.stem, stamp))
    shutil.copy2(path, target)

    # Giữ tối đa `keep` bản gần nhất cho mỗi loại file
    backups = sorted(backup_dir.glob("%s.*.json" % path.stem), key=lambda p: p.name, reverse=True)
    for old in backups[keep:]:
        try:
            old.unlink()
        except OSError:
            pass

    return target


def atomic_write_json(path: Path, data: Any, indent: int = 2, backup: bool = True) -> None:
    """Ghi ra file tạm rồi os.replace để tránh file JSON bị cụt khi crash."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if backup and path.exists():
        backup_json(path)

    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=indent)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())

    os.replace(tmp, path)
