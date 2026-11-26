"""Полный прогон: три магазина (ВкусВилл, Лента, Магнит) на списке из шаблона."""
import sys

sys.path.insert(0, r"C:\Users\User\Documents\ChatGPT\ПРоект\grocery-aggregator")

from backend.importers.excel_importer import generate_template, parse_requirements
from backend.orchestration.compare import run_comparison
from backend.stores_catalog import seed_stores

parsed = parse_requirements(generate_template())
requirements, errors = parsed.requirements, parsed.errors
print("Требований:", len(requirements), "| ошибок:", len(errors))

stores = seed_stores()
config = {
    "ВкусВилл": {"enabled": True, "travel": 12, "methods": ["in_store"]},
    "ЛЕНТА": {"enabled": True, "travel": 8, "methods": ["in_store"], "store_code": "4161",
              "region": "moscow"},
    "Магнит": {"enabled": True, "travel": 15, "methods": ["in_store"], "store_code": "303857"},
}
for s in stores:
    cfg = config.get(s["name"])
    if not cfg:
        continue
    s["enabled"] = cfg["enabled"]
    s["travel_time_one_way_min"] = cfg["travel"]
    s["fulfillment_methods"] = cfg["methods"]
    s["store_code"] = cfg.get("store_code", "")
    s["region"] = cfg.get("region", "")
    s["address"] = "Тестовая точка"

result = run_comparison(requirements, stores, shopping_duration_min=20, price_weight=0.75)
print("\nПолная корзина найдена:", not result["no_complete_basket"])
print("Ошибки источников:", result["failed_sources"])
for opt in result["options"]:
    print(f"\n[{opt['store_name']}] итог={opt['total_payable']} время={opt['time_label']} "
          f"{opt['coverage_label']}")
    for item in opt["items"]:
        print(f"   - {item['requirement']}: {item['state_label']}"
              + (f" | {item['product']} {item['product_size']} × {item['quantity']} = {item['line_total']} ₽"
                 if item["product"] else ""))
print("\nБыстрее:", [(o["store_name"], o["total_payable"], o["total_time_min"]) for o in result["fastest"]])
print("Дешевле:", [(o["store_name"], o["total_payable"]) for o in result["cheapest"]])
print("Баланс:", [(o["store_name"], o["total_payable"], o["total_time_min"]) for o in result["balanced"]])
