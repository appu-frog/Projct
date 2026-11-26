"""OAuth 2.0 + PKCE для официального MCP-сервера ВкусВилла.

ВкусВилл разрешает полный функционал MCP (в том числе остатки по адресу
доставки) только после авторизации агента: нужно зарегистрировать OAuth-клиент
на https://vkusvill.ru/oauth/registration/ и один раз пройти вход.

Токен хранится в локальном файле состояния приложения и никогда не
выводится в ответы API и логи (§15: не придумывать и не выводить доступы).

Переменные окружения:
  VKUSVILL_CLIENT_ID     — идентификатор клиента из письма-регистрации
  VKUSVILL_CLIENT_SECRET — секрет клиента (необязательно для публичных клиентов)
  VKUSVILL_OAUTH_SCOPE   — запрашиваемые scope (по умолчанию — стандартный набор)
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

AUTHORIZATION_SERVER = "https://oauth.vkusvill.ru/"
AUTHORIZE_URL = AUTHORIZATION_SERVER + "authorize"
TOKEN_URL = AUTHORIZATION_SERVER + "token"
REGISTRATION_URL = "https://vkusvill.ru/oauth/registration/"
# Scope по умолчанию пустой: запрашиваются только права чтения каталога.
# Права на создание корзины, заказ и оплату не запрашиваются и не используются:
# приложение никогда ничего не заказывает.
DEFAULT_SCOPE = ""


@dataclass
class PkceSession:
    """Состояние одного незавершённого входа."""

    verifier: str
    challenge: str
    state: str
    redirect_uri: str
    created_at: float

    def is_expired(self, ttl_seconds: float = 900) -> bool:
        return time.time() - self.created_at > ttl_seconds


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def new_pkce(redirect_uri: str) -> PkceSession:
    verifier = _b64url(secrets.token_bytes(64))
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    return PkceSession(
        verifier=verifier,
        challenge=challenge,
        state=_b64url(secrets.token_bytes(16)),
        redirect_uri=redirect_uri,
        created_at=time.time(),
    )


def client_id() -> Optional[str]:
    value = os.environ.get("VKUSVILL_CLIENT_ID", "").strip()
    return value or None


def authorization_url(session: PkceSession) -> str:
    """Ссылка входа для открытия в браузере."""
    params = {
        "response_type": "code",
        "client_id": client_id() or "",
        "redirect_uri": session.redirect_uri,
        "code_challenge": session.challenge,
        "code_challenge_method": "S256",
        "state": session.state,
        "scope": os.environ.get("VKUSVILL_OAUTH_SCOPE", DEFAULT_SCOPE),
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


def exchange_code(session: PkceSession, code: str) -> dict[str, Any]:
    """Обмен кода на токен."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": session.redirect_uri,
        "client_id": client_id() or "",
        "code_verifier": session.verifier,
    }
    secret = os.environ.get("VKUSVILL_CLIENT_SECRET", "").strip()
    if secret:
        data["client_secret"] = secret
    try:
        response = httpx.post(TOKEN_URL, data=data, timeout=30.0)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Сеть недоступна при обмене кода: {exc}") from exc
    if response.status_code >= 400:
        raise RuntimeError(f"Сервер авторизации ответил {response.status_code}")
    payload = response.json()
    if "access_token" not in payload:
        raise RuntimeError("В ответе сервера авторизации нет access_token")
    return payload


def refresh_token(refresh: str) -> dict[str, Any]:
    """Обновление токена (используется, если срок истёк)."""
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh,
        "client_id": client_id() or "",
    }
    secret = os.environ.get("VKUSVILL_CLIENT_SECRET", "").strip()
    if secret:
        data["client_secret"] = secret
    try:
        response = httpx.post(TOKEN_URL, data=data, timeout=30.0)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Сеть недоступна при обновлении токена: {exc}") from exc
    if response.status_code >= 400:
        raise RuntimeError(f"Сервер авторизации ответил {response.status_code}")
    return response.json()


def token_from_state(state: dict[str, Any]) -> Optional[str]:
    """Токен из сохранённого состояния приложения."""
    if not state:
        return None
    token = state.get("access_token")
    if not token:
        return None
    expires_at = state.get("expires_at")
    if expires_at and time.time() > float(expires_at):
        return None
    return str(token)
