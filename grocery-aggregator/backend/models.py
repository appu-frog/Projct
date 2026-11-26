"""Доменные сущности (§5)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class FulfillmentMethod(str, Enum):
    IN_STORE = "in_store"        # покупка в магазине
    PICKUP = "pickup"            # самовывоз
    COURIER = "courier"          # курьерская доставка
    ROBOT = "robot"              # доставка роботом


class ItemState(str, Enum):
    CONFIRMED = "confirmed"      # Подобрано
    NEEDS_CLARIFICATION = "needs_clarification"  # Нужно уточнение
    NOT_FOUND = "not_found"      # Не найдено
    CHECK_FAILED = "check_failed"  # Не удалось проверить


@dataclass
class Requirement:
    """Позиция списка покупок (требование пользователя)."""
    name: str
    quantity: int                # количество упаковок, целое > 0
    package_size: float          # размер упаковки, > 0
    unit: str                    # мл / г и т.п.
    tolerance: Optional[float]   # допуск на каждую упаковку; None = точный размер (§7)
    required_attributes: list[str] = field(default_factory=list)
    raw_row: dict | None = None  # исходный текст ячеек строки {название столбца: текст} для проверки (§7)
    source_row: Optional[int] = None  # номер строки в импортированном файле


@dataclass
class Store:
    """Магазин и его точка/зона доставки (§5)."""
    id: str
    name: str
    address: str
    enabled: bool = True
    fulfillment_methods: list[FulfillmentMethod] = field(default_factory=list)
    travel_time_one_way_min: Optional[int] = None  # «Пешком в одну сторону, минут» (§10)
    store_code: Optional[str] = None   # код точки источника (Лента, Магнит)
    region: Optional[str] = None       # регион источника (например, «moscow» у Ленты)


@dataclass
class MatchedProduct:
    """Конкретный подобранный товар (§8)."""
    name: str
    attributes: dict
    package_size: float
    unit: str
    quantity: int
    unit_price: float
    line_total: float
    source_url: Optional[str] = None


@dataclass
class ChargeBreakdown:
    """Компоненты итога к оплате (§9). None = неизвестно, не ноль."""
    product_subtotal: float
    delivery: Optional[float] = None
    assembly: Optional[float] = None
    service_fee: Optional[float] = None
    other: Optional[float] = None


@dataclass
class PurchaseOption:
    """Вариант покупки: точка/зона + способ + подобранная корзина (§5)."""
    store: Store
    method: FulfillmentMethod
    matches: list[MatchedProduct]
    item_states: dict[str, ItemState]  # по позициям списка
    charges: ChargeBreakdown
    total_payable: Optional[float]     # None, если есть неизвестные сборы
    total_time_min: Optional[int]      # None, если не подтверждено
    delivery_range_min: Optional[tuple[int, int]] = None  # сохраняем диапазон (§4, §10)
    meets_min_order: bool = True
    last_checked: Optional[datetime] = None
    source_errors: list[str] = field(default_factory=list)
    matched_by_requirement: dict[str, MatchedProduct] = field(default_factory=dict)
    candidates_by_requirement: dict[str, list] = field(default_factory=dict)


@dataclass
class ComparisonRun:
    """Прогон сравнения с меткой времени (§5, §14 — провенанс)."""
    id: str
    created_at: datetime
    requirements: list[Requirement]
    options: list[PurchaseOption]
    failed_sources: list[str]
    settings_snapshot: dict
