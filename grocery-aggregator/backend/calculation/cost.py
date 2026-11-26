"""Расчёт цены: итог к оплате, пороги минимального заказа (§9)."""
from __future__ import annotations

from typing import Optional

from backend.models import ChargeBreakdown, PurchaseOption

RU_UNKNOWN = "неизвестно"


def compute_total(charges: ChargeBreakdown) -> Optional[float]:
    """Итог к оплате. Неизвестные сборы остаются неизвестными — итог None (§9)."""
    components = [charges.delivery, charges.assembly, charges.service_fee, charges.other]
    if any(c is None for c in components):
        return None
    return charges.product_subtotal + sum(c or 0 for c in components)


def check_min_order(option: PurchaseOption, min_order: Optional[float]) -> bool:
    """Порог минимального заказа. Провал порога → вариант недоступен для этой корзины (§9)."""
    if min_order is None:
        return True
    return option.charges.product_subtotal >= min_order


def option_is_cheapest_candidate(option: PurchaseOption) -> bool:
    """Вариант с неподтверждённым итогом не может выиграть «Дешевле» (§9)."""
    return option.total_payable is not None
