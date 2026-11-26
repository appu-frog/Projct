"""Ранжирование: «Быстрее», «Дешевле», «Баланс» (§12)."""
from __future__ import annotations

from dataclasses import dataclass

from backend.models import PurchaseOption


def feasible_complete_options(options: list[PurchaseOption]) -> list[PurchaseOption]:
    """Полные корзины с подтверждёнными данными: проходят порог мин. заказа (§11)."""
    return [o for o in options if o.meets_min_order and o.total_payable is not None]


@dataclass
class Ranked:
    options: list[PurchaseOption]


def rank_fastest(options: list[PurchaseOption]) -> list[PurchaseOption]:
    """По подтверждённому времени ↑; ничья — по цене (§12)."""
    pool = [o for o in feasible_complete_options(options) if o.total_time_min is not None]
    return sorted(pool, key=lambda o: (o.total_time_min, o.total_payable))


def rank_cheapest(options: list[PurchaseOption]) -> list[PurchaseOption]:
    """По подтверждённому итогу ↑; ничья — по времени (§12)."""
    pool = [o for o in feasible_complete_options(options) if o.total_payable is not None]
    return sorted(pool, key=lambda o: (o.total_payable, o.total_time_min if o.total_time_min is not None else float("inf")))


def rank_balanced(options: list[PurchaseOption],
                  price_weight: float = 0.75) -> list[PurchaseOption]:
    """Min-max нормализация цены и времени по набору кандидатов (§12).

    price_weight + time_weight = 1; начально 0.75 / 0.25 (предлагаемое значение,
    подлежит проверке владельцем продукта). Меньший счёт — выше. При равном счёте:
    ниже итог, затем меньше время. Не оптимальность, а наблюдение по кандидатам.
    """
    time_weight = 1 - price_weight
    pool = [o for o in feasible_complete_options(options) if o.total_time_min is not None]
    if len(pool) <= 1:
        return pool

    prices = [o.total_payable for o in pool]
    times = [o.total_time_min for o in pool]
    p_min, p_max = min(prices), max(prices)
    t_min, t_max = min(times), max(times)

    def score(o: PurchaseOption) -> float:
        np = (o.total_payable - p_min) / (p_max - p_min) if p_max > p_min else 0.0
        nt = (o.total_time_min - t_min) / (t_max - t_min) if t_max > t_min else 0.0
        return price_weight * np + time_weight * nt

    return sorted(pool, key=lambda o: (score(o), o.total_payable, o.total_time_min))
