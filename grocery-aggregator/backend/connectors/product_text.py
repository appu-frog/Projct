"""Общий разбор текста товара: размер упаковки, единицы, жирность (§7, §8).

Используется всеми коннекторами: названия у сетей приходят с HTML-сущностями
(&nbsp;), размер может быть записан как в названии, так и приходить отдельным
полем веса. Массу и объём не смешиваем: «900 мл» и «900 г» — разные товары.
"""
from __future__ import annotations

import html
import re
from typing import Any, Optional

_SIZE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(мл|л|г|кг)\b", re.IGNORECASE)
_FAT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def to_float(value: Any) -> Optional[float]:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def clean_text(text: Any) -> str:
    """Развернуть HTML-сущности и убрать лишние пробелы."""
    return re.sub(r"\s+", " ", html.unescape(str(text or ""))).strip()


def normalize_unit(value: float, unit: str) -> tuple[float, str]:
    """л → мл, кг → г (§7)."""
    unit = (unit or "").strip().lower()
    if unit == "л":
        return value * 1000, "мл"
    if unit == "кг":
        return value * 1000, "г"
    return value, unit


def extract_package_sizes(text: str) -> list[tuple[float, str]]:
    """Все размеры упаковки из названия: «Молоко 3,2%, 1400 г, 900 мл» →
    [(1400, 'г'), (900, 'мл')]."""
    found: list[tuple[float, str]] = []
    for match in _SIZE_RE.finditer(clean_text(text)):
        value = to_float(match.group(1))
        if value is None:
            continue
        found.append(normalize_unit(value, match.group(2)))
    return found


def extract_package_size(text: str, preferred_unit: Optional[str] = None
                         ) -> Optional[tuple[float, str]]:
    """Размер упаковки с учётом единицы из требования: молоко в «мл» не должно
    подменяться массой в «г» из того же названия."""
    sizes = extract_package_sizes(text)
    if not sizes:
        return None
    if preferred_unit:
        preferred = preferred_unit.strip().lower()
        for size, unit in sizes:
            if unit == preferred:
                return size, unit
    return sizes[0]


def extract_fat(text: str) -> Optional[str]:
    """Жирность из названия: «Молоко 3,2%» → '3,2%'."""
    match = _FAT_RE.search(clean_text(text))
    if not match:
        return None
    return match.group(1).replace(".", ",") + "%"


def kopecks_to_rubles(value: Any) -> Optional[float]:
    """Цены Ленты и Магнита приходят в копейках (целое число)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    if value <= 0:
        return None
    if int(value) != value:
        return None  # дробная цена = сменились единицы, делить нельзя
    return float(value) / 100
