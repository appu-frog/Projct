"""Коннектор Ленты через скрытое JSON-RPC API сайта (lenta.com).

Доступ неофициальный: официального публичного API у Ленты нет. Формат снят с
сайта и подтверждён проверками живых ответов сообщества (октябрь 2026).

Что нужно настроить в магазине:
  store_code — числовой код точки (например, 4161 для Москвы);
  region     — slug региона из X-Domain («moscow», «spb», «ksdr», «ulyanovsk»).

Что источник отдаёт: цены точки, остаток по точке, состав и вес.
Чего не отдаёт: оценку срока доставки и сборы за доставку — они остаются
неизвестными, поэтому вариант доставки не может получить подтверждённый итог.

Приложение только читает каталог: заказов не оформляет.
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from typing import Any, Optional
from urllib.parse import quote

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
    to_float,
)
from backend.models import FulfillmentMethod, Requirement, Store

LENTA_ORIGIN = "https://lenta.com"
LENTA_API = f"{LENTA_ORIGIN}/api-gateway/v1"
MARKETING_PARTNER_KEY = "mp300-b1de0bac2c257f3257bf5ef2eea4ecbc"
CLIENT = "angular_web_0.0.2"
APP_VERSION = "0.0.2"
RELEASE_VERSION = "web-12.0.823"
DELIVERY_MODE = "pickup"
REQUEST_GAP_SECONDS = 1.5
RETRIES = 3
RETRY_DELAY = 2.0

# Только чтение каталога. Инструментов заказа у Ленты нет вовсе.
ALLOWED_PATHS = ("/api/rest/sessionGet", "/jrpc/searchItems", "/delivery/mode/set")


class LentaConnector(StoreConnector):
    """Лента: цены и остаток конкретной точки."""

    name = "Лента (неофициальный доступ)"

    def __init__(self, store_code: str = "", region: str = "moscow",
                 timeout: float = 25.0) -> None:
        self.store_code = str(store_code or "").strip()
        self.region = (region or "moscow").strip() or "moscow"
        self.timeout = timeout
        self._session_token: Optional[str] = None
        self._device_id = str(uuid.uuid4())
        self._last_check: Optional[str] = None
        self._last_request_at = 0.0

    # --- транспорт --------------------------------------------------------

    def _headers(self, json_body: bool = False) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Accept-Language": "ru-RU,ru;q=0.9",
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:156.0) "
                           "Gecko/20100101 Firefox/156.0"),
            "Referer": f"{LENTA_ORIGIN}/",
            "Origin": LENTA_ORIGIN,
            "X-Retail-Brand": "lo",
            "X-Platform": "omniweb",
            "X-Device-OS": "Web",
            "X-Delivery-Mode": DELIVERY_MODE,
            "X-Query-Host": "lenta.com",
            "App-Version": APP_VERSION,
            "X-Domain": self.region,
            "Client": CLIENT,
            "MarketingPartnerKey": MARKETING_PARTNER_KEY,
            "X-Device-Web-Platform": "desktop_web",
            "X-Device-Id": self._device_id,
            "DeviceID": self._device_id,
        }
        if self._session_token:
            headers["SessionToken"] = self._session_token
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _pace(self) -> None:
        wait = REQUEST_GAP_SECONDS - (time.time() - self._last_request_at)
        if wait > 0:
            time.sleep(wait)
        self._last_request_at = time.time()

    def _post(self, url: str, *, form: Optional[str] = None,
              body: Optional[dict[str, Any]] = None) -> Any:
        """POST с повторами: сеть у магазина отвечает не всегда, а «нет ответа»
        не должно выглядеть как «товара нет» (§8)."""
        last_error = ""
        for attempt in range(RETRIES + 1):
            self._pace()
            headers = self._headers(json_body=body is not None)
            if form is not None:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    response = client.post(url, headers=headers,
                                           content=form if form is not None else None,
                                           json=body)
            except httpx.HTTPError as exc:
                last_error = f"Сеть недоступна: {exc}"
                if attempt < RETRIES:
                    time.sleep(RETRY_DELAY * (attempt + 1))
                    continue
                raise ConnectorError(last_error) from exc
            if response.status_code >= 400:
                if response.status_code in (401, 403):
                    raise ConnectorError(
                        f"Лента отклонила запрос (HTTP {response.status_code}): доступ блокируется "
                        "WAF или нужна другая сеть. Проверить источник не удалось.")
                raise ConnectorError(f"Лента ответила HTTP {response.status_code}")
            try:
                return response.json()
            except ValueError as exc:
                raise ConnectorError("Лента вернула не JSON") from exc
        raise ConnectorError(last_error or "Лента не ответила")

    # --- сессия и точка ---------------------------------------------------

    def _ensure_session(self) -> None:
        if self._session_token:
            return
        head = {
            "Head": {
                "MarketingPartnerKey": MARKETING_PARTNER_KEY,
                "Version": RELEASE_VERSION,
                "Client": CLIENT,
                "Method": "sessionGet",
                "DeviceId": self._device_id,
                "Domain": self.region,
            },
            "Body": {},
        }
        data = self._post(f"{LENTA_ORIGIN}/api/rest/sessionGet",
                          form=f"request={quote(json.dumps(head))}")
        if isinstance(data, dict) and data.get("Head", {}).get("Status") not in (None, "success"):
            errors = data.get("Body", {}).get("ErrorList") or []
            reason = "; ".join(str(e.get("Description") or e.get("Class")) for e in errors)
            raise ConnectorError(f"Лента не выдала сессию: {reason or 'неизвестная причина'}")
        token = (data or {}).get("Body", {}).get("SessionToken")
        if not token:
            raise ConnectorError("Лента не вернула SessionToken (смена API?)")
        self._session_token = str(token)

    def _bind_store(self) -> None:
        """Привязка сессии к точке: единственное подтверждение магазина у Ленты."""
        if not self.store_code.isdigit():
            raise ConnectorError("Не задан код точки Ленты (store_code) в настройках магазина.")
        data = self._post(f"{LENTA_API}/delivery/mode/set",
                          body={"type": DELIVERY_MODE, "storeId": int(self.store_code)})
        returned = str((data or {}).get("storeId", ""))
        if returned and returned != str(int(self.store_code)):
            raise ConnectorError(
                f"Лента выбрала точку {returned} вместо {int(self.store_code)}")

    # --- интерфейс коннектора --------------------------------------------

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(
            branch_selection=True,       # цены и остаток относятся к точке
            fulfillment_methods=[FulfillmentMethod.IN_STORE],
            price=True,
            stock=True,                  # остаток по точке приходит в выдаче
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
        self._ensure_session()
        self._bind_store()
        data = self._post(f"{LENTA_ORIGIN}/jrpc/searchItems", body={
            "method": "searchItems",
            "params": {"query": query, "count": 12, "offset": 0, "filters": []},
            "jsonrpc": "2.0",
        })
        if isinstance(data, dict) and data.get("error"):
            message = (data.get("error") or {}).get("message") or "неизвестная ошибка"
            raise ConnectorError(f"Лента: {message}")
        items = ((data or {}).get("result") or {}).get("items") or []
        self._last_check = datetime.now().isoformat(timespec="seconds")
        offers: list[ProductOffer] = []
        for item in items:
            offer = self._to_offer(item, requirement.unit)
            if offer is not None:
                offers.append(offer)
        return offers

    def _to_offer(self, item: dict[str, Any], preferred_unit: Optional[str]
                  ) -> Optional[ProductOffer]:
        name = clean_text(item.get("name"))
        if not name:
            return None
        prices = item.get("prices") or {}
        price = kopecks_to_rubles(prices.get("price"))
        if price is None:
            return None

        package = extract_package_size(name, preferred_unit)
        if package is None:
            weight = item.get("weight") or {}
            grams = to_float(weight.get("net"))
            if grams is None:
                grams = to_float(item.get("netWeight"))
            if grams is None:
                return None
            package = (float(grams), "г")
        package_size, unit = package

        attributes: dict[str, Any] = {"Название": name}
        for attribute in item.get("attributes") or []:
            key = clean_text(attribute.get("name"))
            value = attribute.get("value")
            if key and value:
                attributes[key] = clean_text(value)
        fat = extract_fat(name)
        if fat:
            attributes["Жирность"] = fat
        pack = clean_text((item.get("weight") or {}).get("package") or item.get("package"))
        if pack:
            attributes["Фасовка"] = pack

        # Наличие: остаток по точке. count отсутствует → неизвестно, а не «есть».
        features = item.get("features") or {}
        blocked = item.get("isBlockedForSale") is True or features.get("isBlockedForSale") is True
        count = item.get("count")
        if blocked:
            in_stock: Optional[bool] = False
            quantity_available = 0
        elif isinstance(count, (int, float)) and not isinstance(count, bool):
            in_stock = count > 0
            quantity_available = int(count)
        else:
            in_stock = None
            quantity_available = None

        identifier = item.get("id")
        slug = clean_text(item.get("slug"))
        url = f"{LENTA_ORIGIN}/product/{identifier}/" if identifier else None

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
        """Лента не отдаёт адресные сроки и сборы через этот доступ."""
        return None

    def last_check_time(self) -> Optional[str]:
        return self._last_check
