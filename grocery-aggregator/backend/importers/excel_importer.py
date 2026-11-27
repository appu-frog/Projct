"""Импорт Excel по контракту §7 + генерация примера шаблона с русскими колонками.

parse_requirements возвращает ImportResult: нормализованные требования, ошибки
(по файлу целиком или по отдельной строке) и предупреждения. Ошибочные строки
не отбрасываются молча: по каждой сообщается номер строки, исходный текст и
действие на русском. Файл с неверными заголовками построчно не разбирается.
"""
from __future__ import annotations

import io
import re
from decimal import Decimal
from typing import Any, NamedTuple

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from backend.models import Requirement

COLUMNS = [
    "Название",
    "Количество упаковок",
    "Размер упаковки",
    "Единица",
    "Допуск размера",
    "Обязательные характеристики",
]

HEADER_ROW = 1

# Единицы контракта (§7): базовые и приводимые к ним. Масса и объём не смешиваются,
# другие единицы не трактуются.
UNIT_TO_BASE = {"мл": "мл", "л": "мл", "г": "г", "кг": "г"}
UNIT_FACTOR = {"мл": 1, "л": 1000, "г": 1, "кг": 1000}

# Число из ячейки: 1000, 1,5 или 1.5. Знак допускается, чтобы честно сообщить о нуле
# и отрицательных значениях, а не назвать их «не числом».
_NUMBER_RE = re.compile(r"^[+-]?\d+(?:([.,])(\d+))?$")

# Подсказка-действие для столбца, который нужно заполнить или исправить.
HINTS = {
    "Название": "впишите название товара.",
    "Количество упаковок": "укажите целое число упаковок больше нуля, например 2.",
    "Размер упаковки": (
        "укажите размер одной упаковки числом больше нуля (например, 1000), "
        "а единицу — в столбце «Единица»."
    ),
    "Единица": "укажите мл, л, г или кг.",
    "Допуск размера": (
        "укажите допуск числом от 0 в той же единице, что и размер (например, 100), "
        "или оставьте ячейку пустой — тогда размер будет точным."
    ),
}

# Действие, когда число выходит за допустимые границы.
RANGE_HINTS = {
    "Количество упаковок": "количество должно быть больше нуля; удалите строку, если товар не нужен.",
    "Размер упаковки": "размер должен быть больше нуля.",
    "Допуск размера": (
        "допуск не может быть отрицательным; укажите число от 0 или оставьте ячейку пустой."
    ),
}

# Сигнатура Excel 2003 (.xls) и других файлов OLE2 — самая вероятная ошибка формата.
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class ImportResult(NamedTuple):
    requirements: list[Requirement]
    # {"scope": "file" | "row", "row": номер строки Excel или None,
    #  "raw": исходный текст (заголовки списком, строка — словарём) или None,
    #  "errors": [сообщения на русском]}
    errors: list[dict[str, Any]]
    # {"row": номер строки Excel или None, "message": сообщение}; импорту не мешают
    notices: list[dict[str, Any]]


class _UnreadableFile(Exception):
    """Файл не открылся как книга Excel (.xlsx)."""


def generate_template() -> bytes:
    """Пример шаблона (§7): заголовок + строка на каждое требование."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Список покупок"
    ws.append(COLUMNS)
    # Иллюстративные требования, не реальная корзина пользователя (§7).
    ws.append(["Молоко", 2, 1000, "мл", 100, "Жирность 3,2%"])
    ws.append(["Хлеб", 1, 400, "г", 50, "Ржаной"])
    ws.append(["Пармезан", 1, 200, "г", 20, "Выдержка не менее 6 месяцев"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def parse_requirements(file_bytes: bytes) -> ImportResult:
    """Разбор файла в требования + ошибки + предупреждения (§7)."""
    try:
        cells = _read_cells(file_bytes)
    except _UnreadableFile as exc:
        return ImportResult([], [_error("file", None, None, [str(exc)])], [])

    if not cells:
        return ImportResult([], [_error("file", None, None, [
            "Файл пуст: на листе нет данных. Заполните список по шаблону "
            "(«Скачать пример шаблона») и загрузите снова."
        ])], [])

    header = {col: text for (row, col), text in cells.items() if row == HEADER_ROW}
    problems = _header_problems(header)
    if problems:
        return ImportResult(
            [], [_error("file", HEADER_ROW, [header[col] for col in sorted(header)], problems)], []
        )

    column_of = {_norm_header(text): col for col, text in header.items()}
    notices = _unknown_column_notices(header)

    # Ключи строки — канонические названия столбцов из шаблона: заголовки в
    # файле могут отличаться регистром и пробелами, а разбор строки ждёт
    # ровно «Название», «Единица» и остальные (§7).
    canonical_columns = [(name, column_of.get(_norm_header(name)))
                         for name in COLUMNS]

    # Значения в столбце без заголовка прочитать нельзя — о потере сообщаем, а не молчим.
    unlabeled = sorted({col for row, col in cells if row > HEADER_ROW and col not in header})
    if unlabeled:
        letters = ", ".join(get_column_letter(col) for col in unlabeled)
        if len(unlabeled) == 1:
            notices.append({"row": HEADER_ROW, "message": f"В столбце {letters} нет заголовка — его значения не учитываются."})
        else:
            notices.append({"row": HEADER_ROW, "message": f"В столбцах {letters} нет заголовков — их значения не учитываются."})

    requirements: list[Requirement] = []
    errors: list[dict[str, Any]] = []
    for row_num in sorted({row for row, _ in cells if row > HEADER_ROW}):
        raw = {name: cells.get((row_num, col), "")
               for name, col in canonical_columns if col is not None}
        if not any(raw.values()):
            errors.append(_error("row", row_num, raw, [
                "нет данных в столбцах шаблона — заполните строку по шаблону или удалите её."
            ]))
            continue
        requirement, problems = _parse_row(row_num, raw)
        if problems:
            errors.append(_error("row", row_num, raw, problems))
            continue
        if requirement.tolerance is not None and requirement.tolerance >= requirement.package_size:
            # Допуск указывается в единице столбца «Единица»: «1,5 л» с допуском «100» —
            # это 100 л, а не 100 мл. Похоже на путаницу единиц — сообщаем, не блокируя.
            notices.append({
                "row": row_num,
                "message": (
                    f"«Допуск размера» = {raw['Допуск размера']} не меньше «Размер упаковки» = "
                    f"{raw['Размер упаковки']} {raw['Единица']}. Проверьте, что допуск указан "
                    "в той же единице, что и размер."
                ),
            })
        requirements.append(requirement)

    return ImportResult(requirements, errors, notices)


def _error(scope: str, row: int | None, raw: Any, messages: list[str]) -> dict[str, Any]:
    return {"scope": scope, "row": row, "raw": raw, "errors": messages}


def _read_cells(file_bytes: bytes) -> dict[tuple[int, int], str]:
    """Непустые ячейки активного листа: {(номер строки, номер столбца): исходный текст}.

    Координаты берутся из ячеек, поэтому номера строк совпадают с Excel даже при
    пустых строках в начале листа.
    """
    try:
        workbook = load_workbook(io.BytesIO(file_bytes), data_only=True)
    except Exception as exc:
        raise _UnreadableFile(_unreadable_message(file_bytes)) from exc
    try:
        cells: dict[tuple[int, int], str] = {}
        for row in workbook.active.iter_rows():
            for cell in row:
                text = _cell_text(cell.value)
                if text:
                    cells[(cell.row, cell.column)] = text
        return cells
    except Exception as exc:
        raise _UnreadableFile(_unreadable_message(file_bytes)) from exc
    finally:
        workbook.close()


def _unreadable_message(file_bytes: bytes) -> str:
    if not file_bytes:
        return (
            "Файл пуст: в нём нет данных. Заполните список по шаблону "
            "(«Скачать пример шаблона») и загрузите снова."
        )
    if file_bytes[:8] == _OLE2_MAGIC:
        return (
            "Файл не является книгой Excel (.xlsx): похоже, это книга в старом формате .xls. "
            "Откройте её в Excel, выберите «Файл» → «Сохранить как» → «Книга Excel (*.xlsx)» "
            "и загрузите снова."
        )
    return (
        "Файл не удалось открыть как книгу Excel (.xlsx). Сохраните список в формате .xlsx "
        "(в Excel: «Файл» → «Сохранить как» → «Книга Excel (*.xlsx)») и загрузите снова."
    )


def _cell_text(value: Any) -> str:
    """Исходный текст ячейки; у чисел убирается лишний «.0» (2.0 → «2»)."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _norm_header(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip().casefold()


def _norm_unit(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def _header_problems(header: dict[int, str]) -> list[str]:
    """Обязательные столбцы на месте и без повторов; иначе файл не разбирается."""
    positions: dict[str, list[int]] = {}
    for col, text in header.items():
        positions.setdefault(_norm_header(text), []).append(col)

    problems = []
    missing = [name for name in COLUMNS if _norm_header(name) not in positions]
    if missing:
        names = ", ".join(f"«{name}»" for name in missing)
        problems.append(
            f"в первой строке файла нет обязательных столбцов: {names}. Строки не обработаны. "
            "Заголовки должны быть в первой строке листа — приведите их к шаблону "
            "(«Скачать пример шаблона») и загрузите файл снова."
        )
    for name in COLUMNS:
        cols = positions.get(_norm_header(name), [])
        if len(cols) > 1:
            letters = ", ".join(get_column_letter(col) for col in sorted(cols))
            problems.append(
                f"столбец «{name}» встречается в файле несколько раз (столбцы {letters}). "
                "Оставьте один столбец с этим названием и загрузите файл снова."
            )
    return problems


def _unknown_column_notices(header: dict[int, str]) -> list[dict[str, Any]]:
    """Столбцы вне шаблона не теряются молча: о них сообщается, что они не учитываются."""
    known = {_norm_header(name) for name in COLUMNS}
    unknown = [text for _, text in sorted(header.items()) if _norm_header(text) not in known]
    if not unknown:
        return []
    names = ", ".join(f"«{text}»" for text in unknown)
    if len(unknown) == 1:
        return [{"row": HEADER_ROW, "message": f"Столбец {names} не используется: при сравнении учитываются только столбцы шаблона."}]
    return [{"row": HEADER_ROW, "message": f"Столбцы {names} не используются: при сравнении учитываются только столбцы шаблона."}]


def _read_number(raw: dict[str, str], column: str, problems: list[str],
                 *, required: bool = True, integer: bool = False,
                 allow_zero: bool = False) -> Decimal | None:
    """Обязательное число больше нуля (для допуска — от нуля).

    Неоднозначную запись («2,500» — это 2,5 или 2500?) не трактуем (§7).
    """
    label = f"«{column}»"
    text = raw[column]
    if not text:
        if not required:
            return None
        problems.append(f"не заполнен столбец {label} — {HINTS[column]}")
        return None

    match = _NUMBER_RE.match(text)
    if not match:
        hint = HINTS[column]
        problems.append(
            f"в столбце {label} указано «{text}» — это не число. "
            f"{hint[0].upper() + hint[1:]}"
        )
        return None

    value = Decimal(text.replace(",", "."))
    separator, fraction = match.groups()
    digits = text.lstrip("+-")
    if separator and len(fraction) == 3 and not digits.startswith("0"):
        # Три знака после разделителя и без ведущего нуля: похоже на разряд тысяч.
        short = f"{value.normalize():f}".replace(".", ",")
        thousands = digits.replace(separator, "", 1)
        problems.append(
            f"в столбце {label} неоднозначное значение «{text}»: это {short} или {thousands}? "
            f"Запишите число без разряда тысяч — {short} или {thousands}."
        )
        return None

    if integer and value != value.to_integral_value():
        problems.append(
            f"в столбце {label} указано дробное число «{text}» — укажите целое число упаковок."
        )
        return None
    if value < 0 or (value == 0 and not allow_zero):
        problems.append(f"в столбце {label} указано «{text}» — {RANGE_HINTS[column]}")
        return None
    return value


def _parse_row(row_num: int, raw: dict[str, str]) -> tuple[Requirement | None, list[str]]:
    """Одна строка файла → требование. Собираются все проблемы строки, а не первая."""
    problems: list[str] = []

    if not raw["Название"]:
        problems.append(f"не заполнен столбец «Название» — {HINTS['Название']}")

    quantity = _read_number(raw, "Количество упаковок", problems, integer=True)
    size = _read_number(raw, "Размер упаковки", problems)
    tolerance = _read_number(raw, "Допуск размера", problems, required=False, allow_zero=True)

    unit_text = raw["Единица"]
    unit = _norm_unit(unit_text)
    if not unit_text:
        problems.append(f"не заполнен столбец «Единица» — {HINTS['Единица']}")
    elif unit not in UNIT_TO_BASE:
        problems.append(
            f"в столбце «Единица» указано «{unit_text}» — допустимы только мл, л, г или кг: "
            "масса и объём не переводятся друг в друга."
        )
        unit = ""

    if problems:
        return None, problems

    factor = UNIT_FACTOR[unit]
    attributes = [part.strip() for part in raw["Обязательные характеристики"].split(";") if part.strip()]
    requirement = Requirement(
        name=raw["Название"],
        quantity=int(quantity),
        # Decimal: 2,01 л даёт ровно 2010, а не 2009,9999999999998.
        package_size=float(size * factor),
        unit=UNIT_TO_BASE[unit],
        tolerance=float(tolerance * factor) if tolerance is not None else None,  # None = точный размер
        required_attributes=attributes,
        raw_row=raw,
        source_row=row_num,
    )
    return requirement, []
