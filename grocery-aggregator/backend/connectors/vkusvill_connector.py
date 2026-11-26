"""Коннектор ВкусВилла через официальный MCP-сервер (https://mcp.vkusvill.ru/mcp).

Что источник реально отдаёт (проверено живыми вызовами, §15):
  - поиск по каталогу: название, цена, вес/объём, состав, пищевая ценность, ссылка;
  - список магазинов сети (по городу), карточка товара по id, аналоги, акции.

Чего публичный MCP НЕ отдаёт без OAuth:
  - наличие и остатки по адресу доставки (только для авторизованных);
  - адресные оценки сроков доставки, стоимость доставки и сборы;
  - порог минимального заказа.

Поэтому наличие остаётся НЕИЗВЕСТНЫМ (None), а доставка/сборы — неизвестны:
вариант с доставкой не может получить подтверждённый итог и не выигрывает
категорию «Дешевле» (§9). Цена каталога — это цена каталога; наличие в
конкретной точке не подтверждается (§5).
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

from backend.connectors.base import (
    ConnectorCapabilities,
    ConnectorError,
    DeliveryInfo,
    ProductOffer,
    StoreConnector,
)
from backend.connectors.mcp_client import McpClient, McpError
from backend.connectors.product_text import (
    clean_text,
    extract_fat,
    extract_package_size,
    to_float,
)
from backend.models import FulfillmentMethod, Requirement, Store

MCP_URL = "https://mcp.vkusvill.ru/mcp"

# ЖЁСТКОЕ ОГРАНИЧЕНИЕ: разрешены только инструменты чтения каталога.
# Инструменты корзины и заказов (vkusvill_cart_link_create, заказы, оплата)
# никогда не вызываются: приложение не заказывает и не оформляет покупки.
ALLOWED_TOOLS = frozenset({
    "vkusvill_products_search",
    "vkusvill_product_details",
    "vkusvill_products_discount",
    "vkusvill_shops",
})

_SEARCH_FIELDS = [
    "id", "name", "description", "price", "unit", "weight", "rating",
    "url", "images", "category", "properties",
]

class VkusvillConnector(StoreConnector):
    """Коннектор к официальному MCP-серверу ВкусВилла."""

    name = "ВкусВилл (MCP)"

    def __init__(self, url: str = MCP_URL, timeout: float = 30.0,
                 max_pages: int = 3, token: Optional[str] = None) -> None:
        self.url = url
        self.timeout = timeout
        self.max_pages = max_pages
        self.token = token
        self._client: Optional[McpClient] = None
        self._last_check: Optional[str] = None

    # --- служебное --------------------------------------------------------

    def _mcp(self) -> McpClient:
        if self._client is None:
            self._client = McpClient(self.url, timeout=self.timeout, token=self.token)
        return self._client

    def _call(self, tool: str, arguments: Optional[dict[str, Any]] = None) -> Any:
        if tool not in ALLOWED_TOOLS:
            raise ConnectorError(f"Инструмент «{tool}» запрещён: приложение только читает каталог.")
        try:
            data = self._mcp().call_tool(tool, arguments)
        except McpError as exc:
            raise ConnectorError(f"Источник недоступен: {exc}") from exc
        if isinstance(data, dict) and data.get("ok") is False:
            error = data.get("error") or {}
            raise ConnectorError(f"Источник вернул ошибку: {error.get('message', 'неизвестно')}")
        if isinstance(data, dict) and isinstance(data.get("data"), dict):
            return data["data"]
        return data

    # --- интерфейс коннектора -------------------------------------------

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(
            branch_selection=False,     # магазины сети есть, но привязки к адресу нет
            fulfillment_methods=[FulfillmentMethod.IN_STORE],
            price=True,
            stock=False,                # наличие видно только с OAuth и адресом
            quantity_info=False,
            fees=False,                 # сборы и доставка неизвестны
            delivery_estimate=False,
            delivery_range=False,
            min_order_threshold=False,
        )

    def search_products(self, store: Store, requirement: Requirement) -> list[ProductOffer]:
        """Поиск кандидатов по названию из списка покупок.

        Сначала ищем с уточнением по характеристикам («Хлеб Ржаной»), затем
        по одному названию. Сервер отдаёт максимум 10 товаров на страницу,
        поэтому берём несколько страниц.
        """
        name = requirement.name.strip()
        if not name:
            return []
        queries = [f"{name} {a}".strip() for a in requirement.required_attributes]
        queries.append(name)
        for query in queries:
            offers = self._search_query(query, requirement.unit)
            if offers:
                return offers
        return []

    def _search_query(self, query: str,
                      preferred_unit: Optional[str] = None) -> list[ProductOffer]:
        offers: list[ProductOffer] = []
        for page in range(1, self.max_pages + 1):
            data = self._search_page(query, page)
            self._last_check = datetime.now().isoformat(timespec="seconds")
            items = (data or {}).get("items") or []
            for item in items:
                offer = self._to_offer(item, preferred_unit)
                if offer is not None:
                    offers.append(offer)
            meta = (data or {}).get("meta") or {}
            if not items or not meta.get("has_more"):
                break
        return offers

    def _search_page(self, query: str, page: int) -> Any:
        """Страница поиска. Остаток запрашивается только при авторизации."""
        fields = list(_SEARCH_FIELDS)
        if self.token:
            fields.append("available_quantity")
        try:
            return self._call("vkusvill_products_search", {
                "q": query,
                "mode": "custom",
                "fields": fields,
                "limit": 10,
                "page": page,
            })
        except ConnectorError:
            if not self.token:
                raise
            # Источник не отдаёт остатки даже с авторизацией — работаем без него.
            return self._call("vkusvill_products_search", {
                "q": query,
                "mode": "custom",
                "fields": _SEARCH_FIELDS,
                "limit": 10,
                "page": page,
            })

    def _to_offer(self, item: dict[str, Any],
                  preferred_unit: Optional[str] = None) -> Optional[ProductOffer]:
        name = clean_text(item.get("name"))
        if not name:
            return None
        clean_name = name
        price = item.get("price") or {}
        price_value = to_float(price.get("current"))
        if price_value is None:
            return None

        package = extract_package_size(clean_name, preferred_unit)
        if package is None:
            weight = item.get("weight") or {}
            weight_value = to_float(weight.get("value"))
            weight_unit = str(weight.get("unit") or "г")
            if weight_value is None:
                return None
            package = _normalize_unit(weight_value, weight_unit)
        package_size, unit = package

        attributes: dict[str, Any] = {}
        for prop in item.get("properties") or []:
            prop_name = str(prop.get("name") or "").strip()
            prop_value = prop.get("value")
            if prop_name and prop_value:
                attributes[prop_name] = prop_value
        fat = extract_fat(clean_name)
        if fat:
            attributes["Жирность"] = fat
        category = item.get("category") or []
        if category:
            attributes["Категория"] = str(category[0].get("name") or "")
        attributes["Название"] = clean_name

        available = item.get("available_quantity")
        quantity_available: Optional[int] = None
        in_stock: Optional[bool] = None
        if available is not None:
            try:
                quantity_available = int(available)
                in_stock = quantity_available > 0
            except (TypeError, ValueError):
                quantity_available = None

        return ProductOffer(
            name=clean_name,
            attributes=attributes,
            package_size=package_size,
            unit=unit,
            unit_price=price_value,
            in_stock=in_stock,        # без авторизации наличие неизвестно (§15)
            source_url=item.get("url"),
            quantity_available=quantity_available,
        )

    def get_delivery_info(self, store: Store, method: FulfillmentMethod,
                          basket_subtotal: float) -> Optional[DeliveryInfo]:
        """Публичный MCP не отдаёт адресные сроки и сборы — остаётся неизвестным."""
        return None

    def list_shops(self, query: str = "", page: int = 1) -> list[dict[str, Any]]:
        """Магазины сети (для ручной настройки точки в настройках)."""
        arguments: dict[str, Any] = {"page": page}
        if query:
            arguments["q"] = query
        data = self._call("vkusvill_shops", arguments)
        items = (data or {}).get("items") or (data or {}).get("shops") or []
        return items if isinstance(items, list) else []

    def last_check_time(self) -> Optional[str]:
        return self._last_check
