"""Сквозная проверка API: магазины → импорт Excel → сравнение (§16)."""
import httpx

BASE = "http://127.0.0.1:8000/api"
client = httpx.Client(base_url=BASE, timeout=300.0)

CONFIG = {
    "ВкусВилл": {"travel": 12, "code": "", "region": ""},
    "ЛЕНТА": {"travel": 8, "code": "4161", "region": "moscow"},
    "Магнит": {"travel": 15, "code": "303857", "region": ""},
}

stores = client.get("/stores").json()["stores"]
for s in stores:
    cfg = CONFIG.get(s["name"])
    if not cfg:
        continue
    s["enabled"] = True
    s["address"] = "Проверочная точка"
    s["travel_time_one_way_min"] = cfg["travel"]
    s["fulfillment_methods"] = ["in_store"]
    s["store_code"] = cfg["code"]
    s["region"] = cfg["region"]
client.put("/stores", json={"stores": stores})
print("Включено магазинов:", len(CONFIG))

template = client.get("/template/download").content
files = {"file": ("Шаблон.xlsx", template,
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
imported = client.post("/import", files=files).json()
print("Импортировано требований:", len(imported["requirements"]),
      "| ошибок:", len(imported["errors"]))

result = client.post("/compare", json={"price_weight": 0.75}).json()
if "error" in result:
    print("ОШИБКА /compare:", result["error"])
    raise SystemExit(1)
print("Ошибки источников:", result.get("failed_sources"))
for opt in result.get("options", []):
    print(f"\n[{opt['store_name']}] итог={opt['total_payable']} время={opt['time_label']} "
          f"{opt['coverage_label']}")
    for item in opt["items"]:
        line = f"   - {item['requirement']}: {item['state_label']}"
        if item["product"]:
            line += f" | {item['product']} {item['product_size']} × {item['quantity']} = {item['line_total']} ₽"
        print(line)
print("\nБыстрее:", [(o["store_name"], o["total_payable"], o["total_time_min"]) for o in result["fastest"]])
print("Дешевле:", [(o["store_name"], o["total_payable"]) for o in result["cheapest"]])
print("Баланс:", [(o["store_name"], o["total_payable"], o["total_time_min"]) for o in result["balanced"]])
print("Неполных вариантов:", len(result.get("incomplete", [])))
