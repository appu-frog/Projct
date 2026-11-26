"""Интерфейс коннектора магазина + отчёт о поддерживаемых полях (§14, §15).

Коннектор сообщает, что он реально поддерживает; неподдерживаемые поля остаются
явно неизвестными (None), не нулём. Сбой одного коннектора не мешает другим.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

from backend.models import FulfillmentMethod, Requirement, Store


@dataclass
class ConnectorCapabilities:
    """Что коннектор фактически поддерживает (§14)."""
    branch_selection: bool = False        # выбор конкретной точки/зоны по адресу
    fulfillment_methods: list[FulfillmentMethod] = field(default_factory=list)
    price: bool = False
    stock: bool = False
    quantity_info: bool = False
    fees: bool = False                    # доставка/сборка/сервис
    delivery_estimate: bool = False
    delivery_range: bool = False
    min_order_threshold: bool = False


@dataclass
class ProductOffer:
    """Нормализованная запись товара из источника."""
    name: str
    attributes: dict
    package_size: float
    unit: str
    unit_price: float
    in_stock: Optional[bool] = None   # None = неизвестно (не «нет в наличии»)
    source_url: Optional[str] = None
    quantity_available: Optional[int] = None  # None = неизвестно


@dataclass
class DeliveryInfo:
    """Адресно-зависимая оценка доставки (§10)."""
    range_min: Optional[tuple[int, int]] = None  # диапазон сохраняется, сортировка по верхней границе
    fees: Optional[dict] = None                  # {delivery, assembly, service_fee, other}; None = неизвестно
    min_order: Optional[float] = None


class StoreConnector(ABC):
    """Адаптер к одному магазину. Данные привязаны к точке/зоне и способу (§5)."""

    name: str = ""

    @abstractmethod
    def capabilities(self) -> ConnectorCapabilities:
        ...

    @abstractmethod
    def search_products(self, store: Store, requirement: Requirement) -> list[ProductOffer]:
        """Поиск кандидатов по требованию. Может поднять ConnectorError."""

    @abstractmethod
    def get_delivery_info(self, store: Store, method: FulfillmentMethod,
                          basket_subtotal: float) -> Optional[DeliveryInfo]:
        """Сборы и оценки доставки для конкретного адреса и способа."""

    @abstractmethod
    def last_check_time(self) -> Optional[str]:
        """Время последней проверки из источника (не кэш, §14)."""


class ConnectorError(Exception):
    """Сбой источника — НЕ «нет в наличии» (§8, §15)."""
