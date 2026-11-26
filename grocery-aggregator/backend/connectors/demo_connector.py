"""Демонстрационный коннектор.

ВНИМАНИЕ: это НЕ интеграция с реальным магазином (§15). Данные фиксированы и
помечены «Демонстрация»; запрещено использовать в реальных сравнениях. Реальный
список магазинов предоставляется владельцем продукта отдельно.
"""
from __future__ import annotations

from datetime import datetime

from backend.connectors.base import (
    ConnectorCapabilities,
    DeliveryInfo,
    ProductOffer,
    StoreConnector,
)
from backend.models import FulfillmentMethod, Requirement, Store

DEMO_LABEL = "Демонстрация"


class DemoConnector(StoreConnector):
    """Тестовые данные для разработки интерфейса, чётко изолированные."""

    name = f"Демо-магазин ({DEMO_LABEL})"

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(
            branch_selection=True,
            fulfillment_methods=[FulfillmentMethod.IN_STORE, FulfillmentMethod.COURIER],
            price=True,
            stock=True,
            quantity_info=True,
            fees=True,
            delivery_range=True,
            min_order_threshold=True,
        )

    def search_products(self, store: Store, requirement: Requirement) -> list[ProductOffer]:
        # Данные для разработки: в будущем здесь будет реальный поиск.
        return []

    def get_delivery_info(self, store: Store, method: FulfillmentMethod,
                          basket_subtotal: float) -> Optional[DeliveryInfo]:
        return None

    def last_check_time(self) -> Optional[str]:
        return datetime.now().isoformat(timespec="seconds")
