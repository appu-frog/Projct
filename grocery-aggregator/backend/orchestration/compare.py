"""Оркестрация сравнения: сбор вариантов, расчёт и ранжирование (§6, §9–§12).

Каждый включённый магазин со своим коннектором даёт отдельные варианты покупки
по каждому поддерживаемому способу получения. Сбой одного источника не мешает
остальным: результаты сохраняются частично, а неудавшиеся источники
показываются отдельно (§14).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from backend.calculation.cost import compute_total
from backend.calculation.ranking import rank_balanced, rank_cheapest, rank_fastest
from backend.calculation.time_estimates import DEFAULT_SHOPPING_DURATION_MIN, option_time
from backend.connectors import get_connector
from backend.connectors.base import StoreConnector
from backend.matching.matcher import match_requirement
from backend.models import (
    ChargeBreakdown,
    ComparisonRun,
    FulfillmentMethod,
    ItemState,
    PurchaseOption,
    Requirement,
    Store,
)

METHOD_LABELS = {
    FulfillmentMethod.IN_STORE: "Покупка в магазине",
    FulfillmentMethod.PICKUP: "Самовывоз",
    FulfillmentMethod.COURIER: "Доставка курьером",
    FulfillmentMethod.ROBOT: "Доставка роботом",
}

STATE_LABELS = {
    ItemState.CONFIRMED: "Подобрано",
    ItemState.NEEDS_CLARIFICATION: "Нужно уточнение",
    ItemState.NOT_FOUND: "Не найдено",
    ItemState.CHECK_FAILED: "Не удалось проверить",
}


@dataclass
class StoreSettings:
    """Запись магазина из локального хранилища."""

    id: str
    name: str
    address: str
    enabled: bool
    connector: Optional[str]
    fulfillment_methods: list[FulfillmentMethod]
    travel_time_one_way_min: Optional[int]
    store_code: Optional[str]
    region: Optional[str]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StoreSettings":
        methods = []
        for raw in data.get("fulfillment_methods") or []:
            try:
                methods.append(FulfillmentMethod(raw))
            except ValueError:
                continue
        travel = data.get("travel_time_one_way_min")
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            address=str(data.get("address", "")),
            enabled=bool(data.get("enabled", False)),
            connector=data.get("connector"),
            fulfillment_methods=methods,
            travel_time_one_way_min=int(travel) if travel not in (None, "") else None,
            store_code=(str(data["store_code"]) if data.get("store_code") not in (None, "") else None),
            region=(str(data["region"]) if data.get("region") not in (None, "") else None),
        )


def _build_store(settings: StoreSettings) -> Store:
    return Store(
        id=settings.id,
        name=settings.name,
        address=settings.address,
        enabled=settings.enabled,
        fulfillment_methods=settings.fulfillment_methods,
        travel_time_one_way_min=settings.travel_time_one_way_min,
        store_code=settings.store_code,
        region=settings.region,
    )


def _collect_option(connector: StoreConnector, store: Store, method: FulfillmentMethod,
                    requirements: list[Requirement],
                    shopping_duration_min: int) -> PurchaseOption:
    """Собирает один вариант покупки по требованиям списка."""
    matches = []
    matched_by_requirement: dict[str, Any] = {}
    candidates_by_requirement: dict[str, Any] = {}
    states: dict[str, ItemState] = {}
    errors: list[str] = []
    subtotal = 0.0

    for requirement in requirements:
        result = match_requirement(connector, store, requirement)
        states[requirement.name] = result.state
        if result.state == ItemState.CONFIRMED and result.match is not None:
            matches.append(result.match)
            matched_by_requirement[requirement.name] = result.match
            subtotal += result.match.line_total
        elif result.candidates:
            candidates_by_requirement[requirement.name] = list(result.candidates)[:5]
        elif result.state == ItemState.CHECK_FAILED:
            errors.append(f"{requirement.name}: {result.clarification or 'источник не проверен'}")

    delivery_info = connector.get_delivery_info(store, method, subtotal)
    if method == FulfillmentMethod.IN_STORE:
        # У покупки в магазине сборов за доставку нет структурно: это 0, а не «неизвестно» (§9).
        charges = ChargeBreakdown(product_subtotal=subtotal, delivery=0.0, assembly=0.0,
                                  service_fee=0.0, other=0.0)
        delivery_range = None
    else:
        fees = (delivery_info.fees if delivery_info else None) or {}
        charges = ChargeBreakdown(
            product_subtotal=subtotal,
            delivery=fees.get("delivery"),
            assembly=fees.get("assembly"),
            service_fee=fees.get("service_fee"),
            other=fees.get("other"),
        )
        delivery_range = delivery_info.range_min if delivery_info else None

    total = compute_total(charges)
    if not matches:
        # Ничего не подтверждено — итог неизвестен, а не 0 ₽ (§9).
        total = None
    time_min = option_time(store, method, delivery_range, shopping_duration_min)
    min_order = delivery_info.min_order if delivery_info else None
    meets_min_order = True if min_order is None else subtotal >= min_order

    return PurchaseOption(
        store=store,
        method=method,
        matches=matches,
        item_states=states,
        charges=charges,
        total_payable=total,
        total_time_min=time_min,
        delivery_range_min=delivery_range,
        meets_min_order=meets_min_order,
        last_checked=datetime.now(),
        source_errors=errors,
        matched_by_requirement=matched_by_requirement,
        candidates_by_requirement=candidates_by_requirement,
    )


def _is_complete(option: PurchaseOption, requirements: list[Requirement]) -> bool:
    return all(option.item_states.get(r.name) == ItemState.CONFIRMED for r in requirements)


def _fees_summary(charges: ChargeBreakdown) -> str:
    parts = []
    labels = {
        "delivery": "доставка",
        "assembly": "сборка",
        "service_fee": "сервисный сбор",
        "other": "прочее",
    }
    for key, label in labels.items():
        value = getattr(charges, key)
        if value is None:
            parts.append(f"{label} — неизвестно")
        elif value:
            parts.append(f"{label} {value:.0f} ₽")
    if not parts:
        return "нет"
    return ", ".join(parts)


def serialize_option(option: PurchaseOption, requirements: list[Requirement],
                     complete: bool) -> dict[str, Any]:
    """Представление варианта для интерфейса и хранения."""
    found = sum(1 for s in option.item_states.values() if s == ItemState.CONFIRMED)
    total = len(requirements)
    items = []
    for requirement in requirements:
        state = option.item_states.get(requirement.name, ItemState.NOT_FOUND)
        match = option.matched_by_requirement.get(requirement.name)
        candidates = [
            {
                "name": c.name,
                "package_size": c.package_size,
                "unit": c.unit,
                "unit_price": c.unit_price,
                "in_stock": c.in_stock,
                "source_url": c.source_url,
            }
            for c in (option.candidates_by_requirement.get(requirement.name) or [])
        ]
        items.append({
            "requirement": requirement.name,
            "quantity": requirement.quantity,
            "package_size": requirement.package_size,
            "unit": requirement.unit,
            "tolerance": requirement.tolerance,
            "required_attributes": requirement.required_attributes,
            "state": state.value,
            "state_label": STATE_LABELS[state],
            "product": match.name if match else None,
            "product_size": f"{match.package_size:g} {match.unit}" if match else None,
            "unit_price": match.unit_price if match else None,
            "line_total": match.line_total if match else None,
            "attributes": {k: v for k, v in (match.attributes or {}).items()} if match else {},
            "source_url": match.source_url if match else None,
            "candidates": candidates,
            "candidates_note": ("Кандидаты из каталога: требования (размер или характеристики) "
                                "не подтверждены") if candidates else None,
        })
    time_label = f"{option.total_time_min} мин" if option.total_time_min is not None else None
    delivery_range = None
    if option.delivery_range_min:
        delivery_range = f"{option.delivery_range_min[0]}–{option.delivery_range_min[1]} мин"
    return {
        "store_name": option.store.name,
        "store_address": option.store.address,
        "method": option.method.value,
        "method_label": METHOD_LABELS.get(option.method, option.method.value),
        "total_payable": option.total_payable,
        "total_confirmed": option.total_payable is not None,
        "product_subtotal": option.charges.product_subtotal,
        "fees": {
            "delivery": option.charges.delivery,
            "assembly": option.charges.assembly,
            "service_fee": option.charges.service_fee,
            "other": option.charges.other,
        },
        "fees_summary": _fees_summary(option.charges),
        "total_time_min": option.total_time_min,
        "time_label": time_label,
        "delivery_range": delivery_range,
        "found_count": found,
        "total_count": total,
        "coverage_label": f"Найдено {found} из {total} позиций",
        "complete": complete,
        "last_checked": option.last_checked.isoformat(timespec="seconds") if option.last_checked else None,
        "source_errors": option.source_errors,
        "items": items,
    }


def _shared_comparison(incomplete: dict[str, Any], complete: dict[str, Any]) -> dict[str, Any]:
    """Сравнение по общим позициям запрошенного списка (§11)."""
    complete_items = {i["requirement"]: i for i in complete["items"]}
    shared = []
    inc_total = comp_total = 0.0
    for item in incomplete["items"]:
        # Общая позиция — та, что подтверждена в обоих вариантах; иначе сравнивать
        # нечего (§11).
        if item["state"] == "confirmed" and item["requirement"] in complete_items:
            other = complete_items[item["requirement"]]
            shared.append({
                "requirement": item["requirement"],
                "incomplete_product": item["product"],
                "complete_product": other["product"],
                "incomplete_total": item["line_total"],
                "complete_total": other["line_total"],
            })
            inc_total += item["line_total"] or 0
            comp_total += other["line_total"] or 0
    omitted = [i["requirement"] for i in incomplete["items"]
               if i["state"] != "confirmed"]
    return {
        "shared_positions": shared,
        "shared_count": len(shared),
        "incomplete_shared_total": round(inc_total, 2),
        "complete_shared_total": round(comp_total, 2),
        "difference": round(inc_total - comp_total, 2),
        "omitted": omitted,
    }


def compute_fingerprint(requirements: list[Requirement], stores: list[dict[str, Any]],
                        shopping_duration_min: int, price_weight: float) -> str:
    """Отпечаток входных данных прогона: по нему видно, что список или настройки
    изменились и показанное сравнение больше не актуально (§6, §16.13)."""
    payload = {
        "requirements": [
            [r.name, r.quantity, r.package_size, r.unit, r.tolerance,
             sorted(r.required_attributes or [])]
            for r in requirements
        ],
        "stores": [
            [s.get("id"), s.get("name"), s.get("enabled"), s.get("address"),
             sorted(s.get("fulfillment_methods") or []),
             s.get("travel_time_one_way_min"), s.get("store_code"), s.get("region")]
            for s in stores
        ],
        "shopping_duration_min": shopping_duration_min,
        "price_weight": price_weight,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def run_comparison(requirements: list[Requirement], stores: list[dict[str, Any]],
                   shopping_duration_min: int = DEFAULT_SHOPPING_DURATION_MIN,
                   price_weight: float = 0.75,
                   oauth_token: Optional[str] = None) -> dict[str, Any]:
    """Прогон сравнения по всем включённым магазинам с коннекторами."""
    options: list[PurchaseOption] = []
    failed_sources: list[str] = []
    skipped_sources: list[str] = []
    checked_stores: list[str] = []

    for raw in stores:
        settings = StoreSettings.from_dict(raw)
        if not settings.enabled:
            continue
        connector = (get_connector(settings.connector, oauth_token,
                                   store_code=settings.store_code,
                                   region=settings.region)
                     if settings.connector else None)
        if connector is None:
            # Магазин без источника — это не сбой проверки, а отсутствие подключения.
            skipped_sources.append(f"{settings.name}: источник не подключён")
            continue
        checked_stores.append(settings.name)
        store = _build_store(settings)
        methods = settings.fulfillment_methods or [FulfillmentMethod.IN_STORE]
        for method in methods:
            try:
                option = _collect_option(connector, store, method, requirements,
                                         shopping_duration_min)
            except Exception as exc:  # сбой источника не отменяет остальные магазины (§14)
                failed_sources.append(f"{settings.name} ({METHOD_LABELS.get(method, method.value)}): {exc}")
                continue
            options.append(option)

    complete_options = [o for o in options if _is_complete(o, requirements)]
    incomplete_options = [o for o in options if not _is_complete(o, requirements)]

    fastest = rank_fastest(complete_options)
    cheapest = rank_cheapest(complete_options)
    balanced = rank_balanced(complete_options, price_weight)

    serialized_complete = [serialize_option(o, requirements, True) for o in complete_options]
    serialized_incomplete = [serialize_option(o, requirements, False) for o in incomplete_options]

    best_complete = serialized_complete[0] if serialized_complete else None
    for item in serialized_incomplete:
        item["shared_comparison"] = (_shared_comparison(item, best_complete)
                                     if best_complete else None)

    run = ComparisonRun(
        id="",
        created_at=datetime.now(),
        requirements=requirements,
        options=options,
        failed_sources=failed_sources,
        settings_snapshot={
            "price_weight": price_weight,
            "shopping_duration_min": shopping_duration_min,
            "stores": checked_stores,
        },
    )

    return {
        "created_at": run.created_at.isoformat(timespec="seconds"),
        "input_fingerprint": compute_fingerprint(requirements, stores,
                                                 shopping_duration_min, price_weight),
        "fastest": [serialize_option(o, requirements, True) for o in fastest],
        "cheapest": [serialize_option(o, requirements, True) for o in cheapest],
        "balanced": [serialize_option(o, requirements, True) for o in balanced],
        "complete": serialized_complete,
        "incomplete": serialized_incomplete,
        "options": [serialize_option(o, requirements, _is_complete(o, requirements))
                    for o in options],
        "failed_sources": failed_sources,
        "skipped_sources": skipped_sources,
        "price_weight": price_weight,
        "shopping_duration_min": shopping_duration_min,
        "no_complete_basket": not serialized_complete and bool(requirements),
    }
