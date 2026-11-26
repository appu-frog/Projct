"""Проверка импорта Excel (§7, §16.1–2) на временных файлах — без сети.

Случаи: корректные строки (включая л и кг), неверные заголовки, дробное и
отрицательное количество, нулевой размер, отрицательный допуск, пустые
обязательные поля, испорченный файл. Затем те же файлы через API (/import) на
временном хранилище: пользовательский backend/data/local_state.json не меняется.
"""
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, r"C:\Users\User\Documents\ChatGPT\ПРоект\grocery-aggregator")

from openpyxl import Workbook

from backend.importers.excel_importer import COLUMNS, generate_template, parse_requirements

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CYRILLIC = re.compile(r"[А-Яа-яЁё]")
results = []  # (название, пройдено, пояснение)


def check(name, condition, detail=""):
    results.append((name, bool(condition), detail))
    print(("OK    " if condition else "FAIL  ") + name + (f"\n        {detail}" if detail and not condition else ""))


def xlsx(rows):
    """Книга из списка строк; None — строка без ячеек. Нумерация с первой строки листа."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Список покупок"
    for r, values in enumerate(rows, start=1):
        for c, value in enumerate(values or [], start=1):
            ws.cell(row=r, column=c, value=value)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def row(name="Молоко", qty=1, size=1000, unit="мл", tol="", attrs=""):
    return [name, qty, size, unit, tol, attrs]


TMP = Path(tempfile.mkdtemp(prefix="grocery_import_check_"))
REAL_STATE = Path(r"C:\Users\User\Documents\ChatGPT\ПРоект\grocery-aggregator\backend\data\local_state.json")


def state_digest():
    return hashlib.sha256(REAL_STATE.read_bytes()).hexdigest() if REAL_STATE.exists() else None


state_before = state_digest()

# --- 1. Шаблон -----------------------------------------------------------
tpl = parse_requirements(generate_template())
check("шаблон: 3 требования, без ошибок и предупреждений",
      len(tpl.requirements) == 3 and not tpl.errors and not tpl.notices, f"{tpl.errors}")
milk, bread, parm = tpl.requirements[:3]
check("шаблон: значения как в §7",
      (milk.name, milk.quantity, milk.package_size, milk.unit, milk.tolerance, milk.required_attributes)
      == ("Молоко", 2, 1000.0, "мл", 100.0, ["Жирность 3,2%"])
      and (bread.name, bread.quantity, bread.package_size, bread.unit, bread.tolerance)
      == ("Хлеб", 1, 400.0, "г", 50.0)
      and (parm.package_size, parm.tolerance, parm.required_attributes)
      == (200.0, 20.0, ["Выдержка не менее 6 месяцев"]))
check("шаблон: исходный текст и номер строки сохранены",
      milk.raw_row == {"Название": "Молоко", "Количество упаковок": "2", "Размер упаковки": "1000",
                       "Единица": "мл", "Допуск размера": "100", "Обязательные характеристики": "Жирность 3,2%"}
      and milk.source_row == 2 and parm.source_row == 4, f"{milk.raw_row} | {milk.source_row}")

# --- 2. Корректные строки: л → мл, кг → г, числовые и текстовые ячейки ---
ok = parse_requirements(xlsx([
    COLUMNS,
    ["Вода", 1, "1,5", "л", "0,1", ""],                       # текстовые ячейки, л
    ["Сыр", 2, 0.25, "кг", None, "Выдержка не менее 6 месяцев"],  # числовая ячейка, кг
    ["Кефир", 3, 2.01, "Л", "0,05", ""],                       # 2,01 л — ровно 2010 (не 2009,999…)
    ["Молоко", "2", "1000", " мл ", "  ", "Жирность 3,2%;Ржаный"],
    ["Чай", 1, 100, "г", 0, ""],                               # допуск 0 — это 0, а не «точный размер»
    ["<img src=x onerror=alert(1)>", 1, 100, "г", "", ""],     # содержимое ячейки — просто текст
]))
r = ok.requirements
check("корректные: 6 требований, без ошибок", len(r) == 6 and not ok.errors, f"{ok.errors}")
check("корректные: литры → миллилитры, килограммы → граммы",
      [(x.package_size, x.unit, x.tolerance) for x in r[:4]]
      == [(1500.0, "мл", 100.0), (250.0, "г", None), (2010.0, "мл", 50.0), (1000.0, "мл", None)],
      f"{[(x.package_size, x.unit, x.tolerance) for x in r[:4]]}")
check("корректные: 2,01 л даёт ровно 2010.0 (наивное умножение дало бы 2009.9999999999998)",
      r[2].package_size == 2010.0 and repr(r[2].package_size) == "2010.0", repr(r[2].package_size))
check("корректные: количество, характеристики, допуск 0",
      (r[3].quantity, r[3].required_attributes, r[4].tolerance, r[4].package_size)
      == (2, ["Жирность 3,2%", "Ржаный"], 0.0, 100.0),
      f"{(r[3].quantity, r[3].required_attributes, r[4].tolerance, r[4].package_size)}")
check("корректные: исходный текст строки сохранён рядом с нормализованными значениями",
      r[0].raw_row == {"Название": "Вода", "Количество упаковок": "1", "Размер упаковки": "1,5",
                       "Единица": "л", "Допуск размера": "0,1", "Обязательные характеристики": ""}
      and r[1].raw_row["Размер упаковки"] == "0.25" and r[0].source_row == 2, f"{r[0].raw_row}")
check("корректные: HTML в ячейке не интерпретируется, хранится как текст",
      r[5].name == "<img src=x onerror=alert(1)>", r[5].name)

mixed = parse_requirements(xlsx([COLUMNS, ["Вода", 1, "1,5", "л", "100", ""]]))
check("корректные: допуск ≥ размера (похоже на путаницу единиц) → импортировано с предупреждением",
      len(mixed.requirements) == 1 and mixed.requirements[0].tolerance == 100000.0
      and len(mixed.notices) == 1 and mixed.notices[0]["row"] == 2
      and "не меньше" in mixed.notices[0]["message"] and "в той же единице" in mixed.notices[0]["message"],
      f"{mixed.notices}")

# --- 3. Заголовки --------------------------------------------------------
valid_rows = [COLUMNS, row(), row("Хлеб", 1, 400, "г", 50, "Ржаной")]
bad = parse_requirements(xlsx([["Товар", "Кол-во", "Размер упаковки", "Единица", "Допуск размера",
                                "Обязательные характеристики"], row(), row()]))
check("заголовки: нет обязательных столбцов → файл не принят, строки не разобраны",
      not bad.requirements and len(bad.errors) == 1 and bad.errors[0]["scope"] == "file"
      and bad.errors[0]["row"] == 1, f"{bad.errors}")
msg = bad.errors[0]["errors"][0] if bad.errors else ""
check("заголовки: сообщение называет недостающие столбцы и действие",
      all(s in msg for s in ("«Название»", "«Количество упаковок»", "Строки не обработаны", "загрузите файл снова"))
      and "«Единица»" not in msg, msg)
check("заголовки: исходные заголовки приложены к ошибке",
      bad.errors and bad.errors[0]["raw"] == ["Товар", "Кол-во", "Размер упаковки", "Единица",
                                              "Допуск размера", "Обязательные характеристики"])

titled = parse_requirements(xlsx([["Мой список покупок"]] + valid_rows))
check("заголовки: строка-название над заголовками → файл не принят",
      not titled.requirements and titled.errors[0]["scope"] == "file"
      and "нет обязательных столбцов" in titled.errors[0]["errors"][0], f"{titled.errors}")

dup = parse_requirements(xlsx([COLUMNS + ["Название"], row(), row()]))
check("заголовки: столбец «Название» дважды → файл не принят, указаны столбцы A и G",
      not dup.requirements and "столбцы A, G" in dup.errors[0]["errors"][0], f"{dup.errors}")

reordered = parse_requirements(xlsx([["Единица", "Обязательные характеристики", "Размер упаковки", "Допуск размера",
                                     "Название", "Количество упаковок"],
                                     ["л", "Жирность 3,2%", "1,5", "0,1", "Вода", 2]]))
check("заголовки: столбцы в другом порядке читаются по названиям",
      [(x.name, x.quantity, x.package_size, x.unit, x.tolerance) for x in reordered.requirements]
      == [("Вода", 2, 1500.0, "мл", 100.0)] and not reordered.errors, f"{reordered}")

lower = parse_requirements(xlsx([[" название ", "КОЛИЧЕСТВО УПАКОВОК", "Размер упаковки", "Единица",
                                 "Допуск размера", "Обязательные характеристики"], row()]))
check("заголовки: регистр и пробелы в названиях столбцов не мешают", len(lower.requirements) == 1)

extra = parse_requirements(xlsx([COLUMNS + ["Комментарий"], row() + ["для блинов"], row("Хлеб") + [""]]))
check("заголовки: лишний именованный столбец не блокирует, о нём есть предупреждение",
      len(extra.requirements) == 2 and len(extra.notices) == 1 and "«Комментарий»" in extra.notices[0]["message"],
      f"{extra}")

unlabeled = parse_requirements(xlsx([COLUMNS, row("Вода", 1, "1,5", "л", None, ""), row("Хлеб", 1) + ["заметка"]]))
check("заголовки: значения в столбце без заголовка не теряются молча — есть предупреждение",
      [x.name for x in unlabeled.requirements] == ["Вода", "Хлеб"] and not unlabeled.errors
      and len(unlabeled.notices) == 1 and "В столбце G нет заголовка" in unlabeled.notices[0]["message"],
      f"{unlabeled.notices} {unlabeled.errors}")

check("заголовки: ключи исходного текста — канонические названия столбцов (регистр заголовка в файле любой)",
      lower.requirements[0].raw_row == {"Название": "Молоко", "Количество упаковок": "1", "Размер упаковки": "1000",
                                        "Единица": "мл", "Допуск размера": "", "Обязательные характеристики": ""},
      f"{lower.requirements[0].raw_row}")

empty_sheet = parse_requirements(xlsx([None]))
check("заголовки: пустой лист → ошибка «Файл пуст»",
      empty_sheet.errors[0]["scope"] == "file" and empty_sheet.errors[0]["errors"][0].startswith("Файл пуст"),
      f"{empty_sheet.errors}")

only_header = parse_requirements(xlsx([COLUMNS]))
check("заголовки: только заголовок, без строк → 0 требований и 0 ошибок",
      not only_header.requirements and not only_header.errors)

# --- 4. Строки: количество, размер, допуск, единица, обязательные поля ----
cases = [
    row(),                                        # 2  корректная
    row("Хлеб", "2,5", 400, "г", 50),             # 3  дробное количество (текст)
    row("Хлеб", 2.5, 400, "г", 50),               # 4  дробное количество (число)
    row("Хлеб", -1, 400, "г", 50),                # 5  отрицательное количество
    row("Хлеб", 0, 400, "г", 50),                 # 6  нулевое количество
    row("Хлеб", "два", 400, "г", 50),             # 7  количество — не число
    row("Хлеб", None, 400, "г", 50),              # 8  количество не заполнено
    row(size=0, tol=None),                        # 9  нулевой размер
    row(size=-100, tol=None),                     # 10 отрицательный размер
    row(size="1000 мл", tol=None),                # 11 размер — не число
    row(tol=-50),                                 # 12 отрицательный допуск
    row(tol="±10"),                               # 13 допуск — не число
    row(unit="шт", tol=None),                     # 14 неподдерживаемая единица
    row(unit="л", tol="2,500"),                   # 15 неоднозначный допуск
    row(size="2,500", tol=None),                  # 16 неоднозначный размер
    row("Молоко", None, None, None),              # 17 заполнено только название
    row(unit="литры", tol=None),                  # 18 единица записана словом
    row("Сыр", 1, "1,0001", "кг", None),          # 19 корректная: 1000,1 г
    row("Сыр", 1, "0,500", "кг", None),           # 20 корректная: 500 г (ведущий ноль — не разряд тысяч)
    None,                                         # 21 пустая строка — пропускается
    row("Вода", 1, 1, "л", 0),                    # 22 корректная: 1000 мл, допуск 0
    row("", None, None, None, None, "") + ["заметка вне шаблона"],  # 23 заполнен только столбец без заголовка
    row("", "", "", "", "", ""),                  # 24 строка из пустых ячеек — пропускается
    row("", 1, 1000, "мл", None),                 # 25 не заполнено название
]
bad_rows = parse_requirements(xlsx([COLUMNS] + cases))
reqs, errs = bad_rows.requirements, bad_rows.errors
check("строки: корректные строки импортированы, номер строки в файле сохранён",
      [x.source_row for x in reqs] == [2, 19, 20, 22], f"{[x.source_row for x in reqs]}")
check("строки: (19, 20) — 1,0001 кг и 0,500 кг",
      (reqs[1].package_size, reqs[2].package_size, reqs[2].unit) == (1000.1, 500.0, "г"))
check("строки: ошибочные строки не удалены молча — по каждой есть ошибка с номером строки",
      [e["row"] for e in errs] == list(range(3, 19)) + [23, 25] and all(e["scope"] == "row" for e in errs),
      f"{[e['row'] for e in errs]}")
check("строки: пустые строки 21 и 24 пропущены без ошибки",
      not {21, 24} & {e["row"] for e in errs})

expect = {
    3: ("«Количество упаковок»", "дробное"), 4: ("«Количество упаковок»", "дробное"),
    5: ("«Количество упаковок»", "больше нуля"), 6: ("«Количество упаковок»", "больше нуля"),
    7: ("«Количество упаковок»", "не число"), 8: ("«Количество упаковок»", "не заполнен"),
    9: ("«Размер упаковки»", "больше нуля"), 10: ("«Размер упаковки»", "больше нуля"),
    11: ("«Размер упаковки»", "не число"),
    12: ("«Допуск размера»", "отрицательным"), 13: ("«Допуск размера»", "не число"),
    14: ("«Единица»", "мл, л, г или кг"), 15: ("«Допуск размера»", "неоднозначное"),
    16: ("«Размер упаковки»", "неоднозначное"), 18: ("«Единица»", "мл, л, г или кг"),
    23: (None, "нет данных в столбцах шаблона"), 25: ("«Название»", "не заполнен"),
}
by_row = {e["row"]: e for e in errs}
wrong = {}
for n, (column, word) in expect.items():
    found = by_row.get(n, {"errors": []})["errors"]
    if not (len(found) == 1 and word in found[0] and (column is None or column in found[0])):
        wrong[n] = found
check(f"строки: сообщение называет столбец и причину (по {len(expect)} ошибочным строкам)", not wrong, f"{wrong}")
check("строки: в строке 17 перечислены все незаполненные обязательные поля",
      [s.split("«")[1].split("»")[0] for s in by_row[17]["errors"]]
      == ["Количество упаковок", "Размер упаковки", "Единица"], f"{by_row[17]['errors']}")
check("строки: к ошибке приложен исходный текст строки",
      by_row[3]["raw"] == {"Название": "Хлеб", "Количество упаковок": "2,5", "Размер упаковки": "400",
                           "Единица": "г", "Допуск размера": "50", "Обязательные характеристики": ""},
      f"{by_row[3]['raw']}")
all_messages = [m for e in errs for m in e["errors"]]
check("строки: все сообщения на русском", all(CYRILLIC.search(m) for m in all_messages)
      and all(re.search(r"[А-Яа-я]", m.split(". ")[-1]) for m in all_messages), f"{all_messages}")

print("\nПримеры сообщений:")
for n in (3, 6, 9, 11, 12, 14, 16, 17):
    for m in by_row[n]["errors"]:
        print(f"        строка {n}: {m}")

# --- 5. Испорченные файлы -------------------------------------------------
def unreadable(name, blob, must_contain):
    res = parse_requirements(blob)
    ok = (not res.requirements and len(res.errors) == 1 and res.errors[0]["scope"] == "file"
          and res.errors[0]["row"] is None and all(s in res.errors[0]["errors"][0] for s in must_contain))
    check(f"файл: {name} → понятная ошибка, без исключения", ok, f"{res.errors}")

unreadable("случайные байты", b"\x00\x01not an excel file\xff", ["не удалось открыть", ".xlsx", "загрузите снова"])
unreadable("текст CSV вместо книги", "Название;Количество упаковок\nМолоко;2\n".encode("utf-8"), ["не удалось открыть"])
unreadable("книга Excel 2003 (.xls)", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600, [".xls", "Сохранить как"])
unreadable("пустой файл из 0 байт", b"", ["Файл пуст"])
truncated = generate_template()[:200]
res = parse_requirements(truncated)
check("файл: обрезанная книга → ошибка файла, без исключения",
      not res.requirements and len(res.errors) == 1 and res.errors[0]["scope"] == "file", f"{res.errors}")

# --- 6. Те же файлы через API на временном хранилище ----------------------
from fastapi.testclient import TestClient

from backend.storage.storage import storage

real_path = storage._path
storage._path = TMP / "api_state.json"
try:
    from backend.main import app

    with TestClient(app, base_url="http://testserver/api") as client:
        template = client.get("/template/download")
        check("API: шаблон скачивается как файл .xlsx", template.status_code == 200
              and template.headers["content-type"].startswith(XLSX_MIME)
              and len(parse_requirements(template.content).requirements) == 3)

        def upload(blob):
            return client.post("/import", files={"file": ("Список.xlsx", blob, XLSX_MIME)})

        good = upload(xlsx([COLUMNS, row("Вода", 1, "1,5", "л", None, ""), row("Хлеб", "2,5", 400, "г", 50, "")]))
        body = good.json()
        check("API: корректная строка импортирована, ошибочная показана (HTTP 200)",
              good.status_code == 200 and [x["name"] for x in body["requirements"]] == ["Вода"]
              and body["requirements"][0]["package_size"] == 1500.0
              and [e["row"] for e in body["errors"]] == [3] and body["notices"] == [], f"{body}")

        rejected = upload(xlsx([["Товар", "Кол-во"], row(), row()])).json()
        check("API: неверные заголовки → пустой список и ошибка по файлу",
              rejected["requirements"] == [] and rejected["errors"][0]["scope"] == "file", f"{rejected}")

        stored = client.get("/requirements").json()
        check("API: /requirements возвращает то, что сохранено после импорта",
              stored["requirements"] == rejected["requirements"] and stored["errors"] == rejected["errors"]
              and stored["notices"] == rejected["notices"])

        broken = upload(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
        check("API: испорченный файл → HTTP 200 с ошибкой файла, а не 500",
              broken.status_code == 200 and broken.json()["errors"][0]["scope"] == "file"
              and ".xls" in broken.json()["errors"][0]["errors"][0], f"{broken.status_code} {broken.text[:200]}")

        restored = upload(xlsx([COLUMNS, row("Вода", 1, "1,5", "л", None, "")])).json()
        state = json.loads((TMP / "api_state.json").read_text(encoding="utf-8"))
        check("API: в хранилище лежат исходный текст и номер строки",
              state["current_requirements"] == restored["requirements"]
              and state["current_requirements"][0]["raw_row"]["Размер упаковки"] == "1,5"
              and state["current_requirements"][0]["source_row"] == 2)

        from backend.models import Requirement
        reloaded = [Requirement(**r) for r in state["current_requirements"]]
        check("API: сохранённые требования читаются обратно в Requirement (как в /compare)",
              reloaded[0].package_size == 1500.0 and reloaded[0].unit == "мл")
finally:
    storage._path = real_path

check("хранилище: пользовательский local_state.json не изменён проверкой",
      state_digest() == state_before)

# --- Итог ----------------------------------------------------------------
failed = [name for name, passed, _ in results if not passed]
print(f"\nИтог: {len(results)} проверок, не прошло: {len(failed)}")
if failed:
    print("Временные файлы сохранены для разбора:", TMP)
else:
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if failed else 0)
