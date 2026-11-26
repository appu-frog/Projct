"""Минимальный клиент MCP по Streamable HTTP (JSON-RPC 2.0).

Используется для официального MCP-сервера ВкусВилла (https://mcp.vkusvill.ru/mcp).
Никакой авторизации здесь нет: работают только публичные инструменты. Токены OAuth
в приложение не зашиваются и не логируются (§15: не придумывать доступы).

Ошибки источника превращаются в ConnectorError — сбой источника не должен
превращаться в «нет в наличии» (§8, §15).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx

PROTOCOL_VERSION = "2024-11-05"
_JSON_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


class McpError(Exception):
    """Ошибка вызова MCP-сервера (сеть, протокол, ответ инструмента)."""


@dataclass
class McpClient:
    """Клиент одного удалённого MCP-сервера."""

    url: str
    timeout: float = 30.0
    client_name: str = "grocery-aggregator"
    retries: int = 3
    retry_delay: float = 1.5
    token: Optional[str] = None
    _client: Optional[httpx.Client] = None
    _session_id: Optional[str] = None
    _request_id: int = 0
    _tools: Optional[list[dict[str, Any]]] = None

    # --- низкий уровень -------------------------------------------------

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=self.timeout)
        return self._client

    def _headers(self) -> dict[str, str]:
        headers = dict(_JSON_HEADERS)
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _parse(self, response: httpx.Response) -> Any:
        if response.status_code >= 400:
            raise McpError(f"HTTP {response.status_code}: {response.text[:200]}")
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            payload = None
            for line in response.text.splitlines():
                if line.startswith("data:"):
                    chunk = line[5:].strip()
                    if chunk:
                        payload = chunk
            if payload is None:
                raise McpError("Пустой SSE-ответ MCP-сервера")
            return json.loads(payload)
        return response.json()

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        """POST с повторами: хост бывает недоступен, а сервер ограничивает
        частоту запросов (429)."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            try:
                response = self._http().post(self.url, headers=self._headers(), json=body)
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < self.retries:
                    time.sleep(self.retry_delay * (attempt + 1))
                continue
            if response.status_code == 429 and attempt < self.retries:
                # Ограничение частоты: ждём и повторяем тот же запрос.
                time.sleep(self.retry_delay * (attempt + 2))
                continue
            return response
        if last_exc is not None:
            raise McpError(f"Сеть недоступна: {last_exc}")
        return self._http().post(self.url, headers=self._headers(), json=body)

    def _rpc(self, method: str, params: Optional[dict[str, Any]] = None,
             notify: bool = False) -> Any:
        self._request_id += 1
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if not notify:
            body["id"] = self._request_id
        if params is not None:
            body["params"] = params
        response = self._post(body)
        session = response.headers.get("mcp-session-id")
        if session:
            self._session_id = session
        if notify:
            return None
        data = self._parse(response)
        if isinstance(data, dict) and data.get("error"):
            err = data["error"]
            raise McpError(f"MCP-ошибка {err.get('code')}: {err.get('message')}")
        return data.get("result") if isinstance(data, dict) else data

    # --- протокол MCP ----------------------------------------------------

    def initialize(self) -> None:
        self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": self.client_name, "version": "0.1"},
        })
        try:
            self._rpc("notifications/initialized", {}, notify=True)
        except McpError:
            pass  # уведомление не критично

    def list_tools(self, refresh: bool = False) -> list[dict[str, Any]]:
        if self._tools is not None and not refresh:
            return self._tools
        if self._session_id is None:
            self.initialize()
        result = self._rpc("tools/list") or {}
        self._tools = list(result.get("tools", []))
        return self._tools

    def call_tool(self, name: str, arguments: Optional[dict[str, Any]] = None) -> Any:
        """Вызов инструмента. Возвращает разобранный текстовый результат."""
        if self._session_id is None:
            self.initialize()
        result = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        if not isinstance(result, dict):
            raise McpError("Неожиданный ответ MCP-сервера")
        if result.get("isError"):
            raise McpError(str(result.get("content"))[:300])
        chunks: list[str] = []
        for block in result.get("content", []) or []:
            if isinstance(block, dict) and block.get("type") == "text":
                chunks.append(str(block.get("text", "")))
        text = "\n".join(chunks)
        if not text:
            raise McpError("Инструмент вернул пустой результат")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
        self._session_id = None
        self._tools = None
