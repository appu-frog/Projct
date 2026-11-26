"""Подбор товаров: проверка требований и выбор кандидата (§8).

Четыре состояния позиции:
  confirmed            — Подобрано
  needs_clarification  — Нужно уточнение
  not_found            — Не найдено
  check_failed         — Не удалось проверить

Сбой источника ≠ «не найдено»; неизвестные характеристики не подтверждают
соответствие (§8: «выдержка не менее 6 месяцев» не считается выполненной,
если источник не сообщил о ней).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

from backend.connectors.base import ConnectorError, ProductOffer, StoreConnector
from backend.models import ItemState, MatchedProduct, Requirement, Store

# Слова-служебные, не несут смысла при текстовом подтверждении характеристики.
STOPWORDS = {"не", "менее", "более", "от", "до", "и", "в", "без", "с"}
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass
class MatchResult:
    state: ItemState
    match: Optional[MatchedProduct] = None
    candidates: list[ProductOffer] | None = None
    clarification: Optional[str] = None  # причина «Нужно уточнение» на русском


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("ё", "е").lower()).strip()


def _numbers(text: Any) -> list[float]:
    values = []
    for raw in _NUMBER_RE.findall(str(text or "").replace(",", ".")):
        try:
            values.append(float(raw))
        except ValueError:
            pass
    return values


def _normalize_unit(unit: Any) -> str:
    """Единица из требования или товара в каноническом виде: мл, г."""
    value = str(unit or "").strip().lower()
    if value == "л":
        return "мл"
    if value == "кг":
        return "г"
    return value


def check_size(requirement: Requirement, offer: ProductOffer) -> bool:
    """Допуск относится к каждой упаковке, а не к суммарному количеству (§7).

    Единицы должны совпадать: «900 г» и «1000 мл» — разные товары, и
    сравнивать массу с объёмом нельзя (§7: не interchange mass and volume).
    """
    if _normalize_unit(requirement.unit) != _normalize_unit(offer.unit):
        return False
    tolerance = requirement.tolerance
    if tolerance is None:
        return offer.package_size == requirement.package_size  # точный размер (§4)
    low = requirement.package_size - tolerance
    high = requirement.package_size + tolerance
    return low <= offer.package_size <= high


def _offer_text(offer: ProductOffer) -> str:
    parts = [offer.name]
    for value in (offer.attributes or {}).values():
        parts.append(str(value))
    return _norm(" ".join(parts))


def _values_match(expected: Any, actual: Any) -> bool:
    """Сравнение значений характеристики: числовое — с допуском округления,
    иначе — нормализованное равенство."""
    exp_nums, act_nums = _numbers(expected), _numbers(actual)
    if exp_nums and act_nums:
        return any(abs(e - a) <= 0.15 for e in exp_nums for a in act_nums)
    return _norm(expected) == _norm(actual)


def _split_attribute(attribute: str) -> tuple[str, str]:
    """«Жирность 3,2%» → («Жирность», «3,2%»); «Ржаной» → («», «Ржаной»)."""
    parts = str(attribute or "").strip().split(None, 1)
    if len(parts) == 2 and parts[1]:
        return parts[0], parts[1]
    return "", str(attribute or "").strip()


def _attribute_satisfied(attribute: str, offer: ProductOffer) -> bool:
    """Подтверждение обязательной характеристики данными источника."""
    key, expected = _split_attribute(attribute)
    if key:
        attributes = {_norm(k): v for k, v in (offer.attributes or {}).items()}
        value = attributes.get(_norm(key))
        if value is not None:
            return _values_match(expected, value)
    if not expected:
        return False
    words = [w for w in _norm(expected).split() if w not in STOPWORDS]
    if not words:
        return False
    text = _offer_text(offer)
    return all(word in text for word in words)


def check_attributes(requirement: Requirement, offer: ProductOffer) -> bool:
    """Все обязательные характеристики должны подтверждаться данными источника.

    Отсутствие данных не подтверждает соответствие (§8).
    """
    for attribute in requirement.required_attributes:
        if not _attribute_satisfied(attribute, offer):
            return False
    return True


def match_requirement(
    connector: StoreConnector, store: Store, requirement: Requirement
) -> MatchResult:
    """Поиск кандидатов и выбор минимальной цены среди подтверждённых (§8)."""
    try:
        offers = connector.search_products(store, requirement)
    except ConnectorError as exc:
        return MatchResult(state=ItemState.CHECK_FAILED, clarification=str(exc))

    suitable = [
        o for o in offers
        if o.in_stock is True
        and check_size(requirement, o)
        and check_attributes(requirement, o)
    ]

    if not suitable:
        if offers:
            # Кандидаты есть, но подтверждения не хватает.
            return MatchResult(
                state=ItemState.NEEDS_CLARIFICATION,
                candidates=offers,
                clarification="Найдены похожие товары, но данных недостаточно для подтверждения требований.",
            )
        return MatchResult(state=ItemState.NOT_FOUND)

    best = min(suitable, key=lambda o: o.unit_price)  # минимальная цена (§8)
    match = MatchedProduct(
        name=best.name,
        attributes=best.attributes,
        package_size=best.package_size,
        unit=best.unit,
        quantity=requirement.quantity,
        unit_price=best.unit_price,
        line_total=best.unit_price * requirement.quantity,
        source_url=best.source_url,
    )
    return MatchResult(state=ItemState.CONFIRMED, match=match, candidates=suitable)
