"""Коннекторы магазинов (§14). Реальные — по списку владельца продукта (§18)."""
from backend.connectors.base import ConnectorCapabilities, ConnectorError, StoreConnector
from backend.connectors.demo_connector import DemoConnector, DEMO_LABEL
from backend.connectors.lenta_connector import LentaConnector
from backend.connectors.magnit_connector import MagnitConnector
from backend.connectors.vkusvill_connector import VkusvillConnector

# Реестр реальных коннекторов. Ключ — идентификатор из настроек магазина.
CONNECTORS: dict[str, type[StoreConnector]] = {
    "vkusvill": VkusvillConnector,   # официальный MCP-сервер
    "lenta": LentaConnector,         # неофициальный доступ, требует кода точки
    "magnit": MagnitConnector,       # неофициальный доступ, требует кода точки
}


def get_connector(name: str | None, token: str | None = None,
                  store_code: str | None = None,
                  region: str | None = None) -> StoreConnector | None:
    """Коннектор по идентификатору. Неизвестный или пустой — None (магазин пропускается)."""
    if not name:
        return None
    connector_cls = CONNECTORS.get(str(name).strip().lower())
    if connector_cls is None:
        return None
    if connector_cls is VkusvillConnector:
        return connector_cls(token=token) if token else connector_cls()
    if connector_cls is LentaConnector:
        return connector_cls(store_code=store_code or "", region=region or "moscow")
    if connector_cls is MagnitConnector:
        return connector_cls(store_code=store_code or "")
    return connector_cls()


__all__ = [
    "ConnectorCapabilities",
    "ConnectorError",
    "StoreConnector",
    "DemoConnector",
    "DEMO_LABEL",
    "VkusvillConnector",
    "LentaConnector",
    "MagnitConnector",
    "CONNECTORS",
    "get_connector",
]
