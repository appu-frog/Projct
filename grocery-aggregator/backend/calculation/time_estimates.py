"""Расчёт времени: магазин, доставка, самовывоз (§10)."""
from __future__ import annotations

from typing import Optional

from backend.models import FulfillmentMethod, Store

# Предлагаемое значение по умолчанию (§4, §10) — настраиваемо в настройках.
DEFAULT_SHOPPING_DURATION_MIN = 20


def in_store_time(store: Store, shopping_duration_min: int) -> Optional[int]:
    """Пешком туда + покупка + пешком обратно (§10). Время туда/обратно считается равным."""
    if store.travel_time_one_way_min is None:
        return None
    return 2 * store.travel_time_one_way_min + shopping_duration_min


def delivery_time(delivery_range: Optional[tuple[int, int]]) -> Optional[int]:
    """Диапазон сохраняется на карточке; для сортировки — верхняя граница (§4, §10)."""
    if delivery_range is None:
        return None
    return delivery_range[1]


def pickup_time(preparation_min: Optional[int], travel_one_way_min: Optional[int]) -> Optional[int]:
    """Подготовка может пересекаться с поездкой — без двойного счёта (§10).

    Подготовка и поездка перекрываются: общее время = max(подготовка, поездка туда) + поездка обратно.
    Если надёжный итог не считается — None (оценка неподтверждена).
    """
    if preparation_min is None or travel_one_way_min is None:
        return None
    return max(preparation_min, travel_one_way_min) + travel_one_way_min


def option_time(store: Store, method: FulfillmentMethod,
                delivery_range: Optional[tuple[int, int]],
                shopping_duration_min: int = DEFAULT_SHOPPING_DURATION_MIN) -> Optional[int]:
    if method == FulfillmentMethod.IN_STORE:
        return in_store_time(store, shopping_duration_min)
    if method == FulfillmentMethod.COURIER or method == FulfillmentMethod.ROBOT:
        return delivery_time(delivery_range)
    if method == FulfillmentMethod.PICKUP:
        # Нужны данные источника о подготовке; иначе оценка неподтверждена (§10).
        return None
    return None
