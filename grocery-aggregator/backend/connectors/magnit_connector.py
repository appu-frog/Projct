"""Коннектор Магнита через скрытое JSON-API сайта (magnit.ru/webgate).

Доступ неофициальный: официального публичного API у Магнита нет. Формат взят
из перехваченных запросов сайта (октябрь 2026): POST /webgate/v2/goods/search
с кукой shopCode.

Что нужно настроить в магазине:
  store_code — шестизначный код точки (например, 303857).

Ответ содержит код точки у каждого товара — ответ от чужой точки
отбрасывается с явной ошибкой, а не молча.

Приложение только читает каталог: заказов не оформляет.
"""
from __future__ import annotations

from datetime import datetime
import time
from typing import Any, Optional

import httpx

from backend.connectors.base import (
    ConnectorCapabilities,
    ConnectorError,
    DeliveryInfo,
    ProductOffer,
    StoreConnector,
)
from backend.connectors.product_text import (
    clean_text,
    extract_fat,
    extract_package_size,
    kopecks_to_rubles,
)
from backend.models import FulfillmentMethod, Requirement, Store

MAGNIT_ORIGIN = "https://magnit.ru"
SEARCH_URL = f"{MAGNIT_ORIGIN}/webgate/v2/goods/search"
STORE_TYPE = "express"
CATALOG_TYPE = "3"
RETRIES = 3
RETRY_DELAY = 2.0


def shop_code_key(code: Any) -> str:
    """Код точки без ведущих нулей: «010033» и «10033» — одна точка."""
    if code is None:
        return ""
    return str(code).strip().lstrip("0") or "0"


class MagnitConnector(StoreConnector):
    """Магнит: цены и остаток конкретной точки."""

    name = "Магнит (неофициальный доступ)"

    def __init__(self, store_code: str = "", timeout: float = 25.0) -> None:
        self.store_code = str(store_code or "").strip()
        self.timeout = timeout
        self._last_check: Optional[str] = None

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(
            branch_selection=True,
            fulfillment_methods=[FulfillmentMethod.IN_STORE],
            price=True,
            stock=True,
            quantity_info=True,
            fees=False,                 # сборы и доставка неизвестны
            delivery_estimate=False,
            delivery_range=False,
            min_order_threshold=False,
        )

    def search_products(self, store: Store, requirement: Requirement) -> list[ProductOffer]:
        query = requirement.name.strip()
        if not query:
            return []
        if not self.store_code:
            raise ConnectorError("Не задан код точки Магнита (store_code) в настройках магазина.")
        body = {
            "includeAdultGoods": True,
            "pagination": {"offset": 0, "limit": 36},
            "sort": {"order": "desc", "type": "popularity"},
            "term": query,
            "storeCode": self.store_code,
            "storeType": STORE_TYPE,
            "catalogType": CATALOG_TYPE,
        }
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:156.0) "
                           "Gecko/20100101 Firefox/156.0"),
            "Origin": MAGNIT_ORIGIN,
            "Referer": f"{MAGNIT_ORIGIN}/",
            "Cookie": f'shopCode="{self.store_code}"',
        }
        last_error = ""
        for attempt in range(RETRIES + 1):
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    response = client.post(SEARCH_URL, headers=headers, json=body)
            except httpx.HTTPError as exc:
                last_error = f"Сеть недоступна: {exc}"
                if attempt < RETRIES:
                    time.sleep(RETRY_DELAY * (attempt + 1))
                    continue
                raise ConnectorError(last_error) from exc
            if response.status_code >= 400:
                if response.status_code in (403, 429):
                    raise ConnectorError(
                        f"Магнит ответил HTTP {response.status_code}. Доступ неофициальный, "
                        "сеть могла заблокировать запрос или сработал лимит частоты.")
                raise ConnectorError(f"Магнит ответил HTTP {response.status_code}")
            try:
                data = response.json()
            except ValueError as exc:
                raise ConnectorError("Магнит вернул не JSON (страница WAF?)") from exc
            break
        else:
            raise ConnectorError(last_error or "Магнит не ответил")
        if not isinstance(data, dict) or "items" not in data:
            raise ConnectorError("В ответе Магнита нет поля items (смена ответа сети?)")
        self._last_check = datetime.now().isoformat(timespec="seconds")

        offers: list[ProductOffer] = []
        for item in data.get("items") or []:
            observed = shop_code_key(item.get("storeCode"))
            if observed and observed != shop_code_key(self.store_code):
                raise ConnectorError(
                    f"Магнит ответил ценами чужой точки ({observed}), настроена "
                    f"{shop_code_key(self.store_code)}")
            offer = self._to_offer(item, requirement.unit)
            if offer is not None:
                offers.append(offer)
        return offers

    def _to_offer(self, item: dict[str, Any], preferred_unit: Optional[str]
                  ) -> Optional[ProductOffer]:
        name = clean_text(item.get("name"))
        if not name:
            return None
        price = kopecks_to_rubles(item.get("price"))
        if price is None:
            return None

        package = extract_package_size(name, preferred_unit)
        if package is None:
            return None
        package_size, unit = package

        attributes: dict[str, Any] = {"Название": name}
        fat = extract_fat(name)
        if fat:
            attributes["Жирность"] = fat
        promotion = item.get("promotion") or {}
        old_price = kopecks_to_rubles(promotion.get("oldPrice"))
        if old_price and old_price > price:
            attributes["Цена до скидки"] = f"{old_price:.2f} ₽"

        quantity = item.get("quantity")
        if isinstance(quantity, (int, float)) and not isinstance(quantity, bool):
            in_stock: Optional[bool] = quantity > 0
            quantity_available: Optional[int] = int(quantity)
        else:
            in_stock = None
            quantity_available = None

        identifier = item.get("productId") or item.get("id")
        url = (f"{MAGNIT_ORIGIN}/product/{identifier}" if identifier else None)

        return ProductOffer(
            name=name,
            attributes=attributes,
            package_size=package_size,
            unit=unit,
            unit_price=price,
            in_stock=in_stock,
            source_url=url,
            quantity_available=quantity_available,
        )

    def get_delivery_info(self, store: Store, method: FulfillmentMethod,
                          basket_subtotal: float) -> Optional[DeliveryInfo]:
        """Через этот доступ сроки доставки и сборы недоступны."""
        return None

    def last_check_time(self) -> Optional[str]:
        return self._last_check
