"""API-эндпоинты (§13, §14)."""
from __future__ import annotations

import uuid
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Response, UploadFile

from backend.calculation.ranking import rank_balanced, rank_cheapest, rank_fastest
from backend.connectors import vkusvill_oauth
from backend.importers.excel_importer import generate_template, parse_requirements
from backend.models import ComparisonRun, FulfillmentMethod, Requirement
from backend.orchestration.compare import compute_fingerprint, run_comparison
from backend.storage.storage import storage
from backend.stores_catalog import seed_stores

router = APIRouter()


@router.get("/template")
def get_template() -> dict:
    """Ссылка на скачивание примера шаблона (§7)."""
    return {"columns": ["Название", "Количество упаковок", "Размер упаковки", "Единица",
                        "Допуск размера", "Обязательные характеристики"]}


@router.get("/template/download")
def download_template() -> Response:
    """Файл шаблона Excel (§7) — отдаём как вложение, а не как JSON."""
    return Response(
        content=generate_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            # Имя файла в RFC 5987: кириллица в обычном заголовке недопустима.
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote("Шаблон_списка_покупок.xlsx"),
        },
    )


@router.post("/import")
async def import_excel(file: UploadFile) -> dict:
    """Разбор Excel: нормализованные требования, ошибки и предупреждения (§7).

    Файл, не прошедший проверку заголовков, не разбирается построчно: список
    заменяется пустым, а ошибка показывается целиком.
    """
    content = await file.read()
    result = parse_requirements(content)
    requirements = [r.__dict__ for r in result.requirements]
    storage.set("current_requirements", requirements)
    storage.set("import_errors", result.errors)
    storage.set("import_notices", result.notices)
    return {"requirements": requirements, "errors": result.errors, "notices": result.notices}


@router.get("/requirements")
def get_requirements() -> dict:
    return {
        "requirements": storage.get("current_requirements", []),
        "errors": storage.get("import_errors", []),
        "notices": storage.get("import_notices", []),
    }


@router.get("/settings")
def get_settings() -> dict:
    return {
        "address": storage.get("address", ""),
        "stores": storage.get("stores", []),
        "shopping_duration_min": storage.get("shopping_duration_min", 20),
        "price_weight": storage.get("price_weight", 0.75),
    }


@router.put("/address")
def set_address(payload: dict) -> dict:
    storage.set("address", payload.get("address", ""))
    return {"address": storage.get("address")}


@router.put("/settings")
def update_settings(payload: dict) -> dict:
    if "shopping_duration_min" in payload:
        storage.set("shopping_duration_min", payload["shopping_duration_min"])
    if "price_weight" in payload:
        storage.set("price_weight", payload["price_weight"])
    return get_settings()


@router.get("/stores")
def list_stores() -> dict:
    """Магазины. При первом запуске — каталог владельца, все отключены и
    не проверены (§15, §18); пользователь настраивает и включает вручную."""
    stores = storage.get("stores")
    if stores is None:
        stores = seed_stores()
        storage.set("stores", stores)
    return {"stores": stores}


@router.put("/stores")
def save_stores(payload: dict) -> dict:
    """Добавление, правка, отключение и повторное включение магазинов (§13)."""
    storage.set("stores", payload.get("stores", []))
    return {"stores": storage.get("stores")}


@router.post("/compare")
def compare_basket(payload: dict) -> dict:
    """Прогон сравнения по требованию «Сравнить корзину» (§6, §12).

    Собирает варианты по включённым магазинам с подключёнными коннекторами,
    ранжирует по трём категориям и сохраняет прогон с меткой времени.
    Неполные корзины показываются отдельно (§11).
    """
    raw = storage.get("current_requirements", [])
    requirements = [Requirement(**r) for r in raw]
    if not requirements:
        return {"error": "Список пуст. Загрузите файл со списком покупок."}

    price_weight = payload.get("price_weight", storage.get("price_weight", 0.75))
    shopping_duration = storage.get("shopping_duration_min", 20)
    stores = storage.get("stores") or []

    result = run_comparison(requirements, stores, shopping_duration, price_weight,
                             oauth_token=vkusvill_oauth.token_from_state(
                                 storage.get("vkusvill_oauth")))
    result["run_id"] = str(uuid.uuid4())
    storage.set("last_run", result)
    return result


@router.get("/vkusvill/auth/status")
def vkusvill_auth_status() -> dict:
    """Состояние подключения ВкусВилла. Токен не выводится (§15)."""
    state = storage.get("vkusvill_oauth") or {}
    return {
        "connected": bool(vkusvill_oauth.token_from_state(state)),
        "client_id_set": bool(vkusvill_oauth.client_id()),
        "registration_url": vkusvill_oauth.REGISTRATION_URL,
        "expires_at": state.get("expires_at"),
    }


@router.get("/vkusvill/auth/start")
def vkusvill_auth_start() -> dict:
    """Ссылка входа для браузера (OAuth 2.0 + PKCE)."""
    if not vkusvill_oauth.client_id():
        return {
            "error": "Не задан VKUSVILL_CLIENT_ID. Зарегистрируйте OAuth-клиент "
                     f"на {vkusvill_oauth.REGISTRATION_URL} и укажите переменные окружения.",
        }
    redirect_uri = f"http://localhost:8000/api/vkusvill/auth/callback"
    session = vkusvill_oauth.new_pkce(redirect_uri)
    storage.set("vkusvill_pkce", {
        "verifier": session.verifier,
        "challenge": session.challenge,
        "state": session.state,
        "redirect_uri": session.redirect_uri,
        "created_at": session.created_at,
    })
    return {"url": vkusvill_oauth.authorization_url(session)}


@router.get("/vkusvill/auth/callback")
def vkusvill_auth_callback(code: str = "", state: str = "") -> dict:
    """Обработка возврата из браузера: обмен кода на токен."""
    pending = storage.get("vkusvill_pkce") or {}
    if not pending or pending.get("state") != state:
        return {"error": "Сессия входа не найдена или устарела. Начните вход заново."}
    try:
        payload = vkusvill_oauth.exchange_code(
            vkusvill_oauth.PkceSession(
                verifier=pending["verifier"], challenge=pending["challenge"],
                state=pending["state"], redirect_uri=pending["redirect_uri"],
                created_at=pending.get("created_at", 0.0)),
            code)
    except RuntimeError as exc:
        return {"error": str(exc)}
    expires_in = payload.get("expires_in")
    storage.set("vkusvill_oauth", {
        "access_token": payload.get("access_token"),
        "refresh_token": payload.get("refresh_token"),
        "expires_at": (datetime.now().timestamp() + float(expires_in)) if expires_in else None,
    })
    storage.set("vkusvill_pkce", None)
    return {"ok": True, "message": "ВкусВилл подключён. Можно запускать сравнение."}


@router.get("/results")
def get_results() -> dict:
    """Сохранённый последний прогон (виден при перезапуске, §16.15).

    Если список или настройки изменились после прогона, результат помечается
    устаревшим: показывать его как свежий нельзя (§6, §16.13).
    """
    run = storage.get("last_run")
    if not run:
        return {"run": None}
    raw = storage.get("current_requirements", [])
    try:
        requirements = [Requirement(**r) for r in raw]
    except TypeError:
        requirements = []
    stores = storage.get("stores") or []
    fingerprint = compute_fingerprint(
        requirements, stores,
        storage.get("shopping_duration_min", 20),
        storage.get("price_weight", 0.75))
    run = dict(run)
    run["stale"] = run.get("input_fingerprint") != fingerprint
    return {"run": run}
