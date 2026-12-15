"""MCP-сервер для Авито (api.avito.ru).

Переменные окружения:
  AVITO_CLIENT_ID, AVITO_CLIENT_SECRET — ключи из https://www.avito.ru/professionals/api
  AVITO_ALLOW_WRITE=1 — включить инструменты, которые пишут (отправка сообщений).
Платных действий (VAS, продвижение, ставки) сервер не делает вовсе.
"""
import os
import re
import time
from datetime import date, timedelta

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

API = "https://api.avito.ru"
mcp = MCPServer("avito")


class Avito:
    def __init__(self):
        self.http = httpx.Client(base_url=API, timeout=30)
        self._token, self._exp, self._uid = None, 0.0, None

    def _auth(self):
        if self._token and time.time() < self._exp - 60:
            return
        r = self.http.post("/token", data={
            "grant_type": "client_credentials",
            "client_id": os.environ["AVITO_CLIENT_ID"],
            "client_secret": os.environ["AVITO_CLIENT_SECRET"]})
        r.raise_for_status()
        j = r.json()
        if "access_token" not in j:
            raise ToolError(f"Авито не выдал токен: {j}")
        self._token, self._exp = j["access_token"], time.time() + j.get("expires_in", 3600)
        self.http.headers["Authorization"] = "Bearer " + self._token

    def req(self, method, path, **kw):
        self._auth()
        retry = method == "GET" or "/stats/" in path
        for attempt in range(4):
            r = self.http.request(method, path, **kw)
            # Повторяем только чтение: исход записи при 5xx неизвестен, дублировать нельзя.
            if r.status_code == 429 or (r.status_code >= 500 and retry):
                time.sleep(5 * (attempt + 1))
                continue
            break
        if r.status_code >= 400:
            raise ToolError(f"Авито {r.status_code} {method} {path}: {r.text[:500]}")
        return r.json() if r.content else {}

    @property
    def uid(self):
        if self._uid is None:
            self._uid = self.req("GET", "/core/v1/accounts/self")["id"]
        return self._uid


avito = Avito()
CHAT_ID = re.compile(r"[A-Za-z0-9_~:-]{1,128}")


def _chat(chat_id: str) -> str:
    """chat_id подставляется в путь API: только безопасные символы, без / . ? #."""
    if not CHAT_ID.fullmatch(chat_id):
        raise ToolError("Некорректный chat_id")
    return chat_id


def _period(date_from, date_to, days=30):
    to = date_to or str(date.today())
    return date_from or str(date.fromisoformat(to) - timedelta(days=days - 1)), to


@mcp.tool()
def avito_account():
    """Профиль аккаунта Авито и баланс кошелька (real — деньги, bonus — бонусы)."""
    profile = avito.req("GET", "/core/v1/accounts/self")
    avito._uid = profile["id"]
    return {"profile": profile, "balance": avito.req("GET", f"/core/v1/accounts/{avito.uid}/balance/")}


@mcp.tool()
def avito_items(status: str = "active", page: int = 1, per_page: int = 50, category: int | None = None):
    """Список объявлений. status: active, old, removed, blocked, rejected (можно через запятую).
    per_page до 100, page с 1."""
    params = {"status": status, "page": page, "per_page": min(per_page, 100)}
    if category:
        params["category"] = category
    return avito.req("GET", "/core/v1/items", params=params)


@mcp.tool()
def avito_item(item_id: int):
    """Подробности объявления: статус, ссылка, услуги продвижения и сроки."""
    return avito.req("GET", f"/core/v1/accounts/{avito.uid}/items/{item_id}/")


@mcp.tool()
def avito_item_stats(item_ids: list[int], date_from: str | None = None, date_to: str | None = None,
                     fields: list[str] | None = None, period_grouping: str = "day"):
    """Статистика объявлений: просмотры, контакты, избранное. До 200 объявлений за раз.
    Даты YYYY-MM-DD (по умолчанию последние 30 дней, глубина API — 270 дней).
    fields: uniqViews, uniqContacts, uniqFavorites. period_grouping: day, week, month."""
    df, dt = _period(date_from, date_to)
    return avito.req("POST", f"/stats/v1/accounts/{avito.uid}/items", json={
        "dateFrom": df, "dateTo": dt, "itemIds": item_ids[:200],
        "fields": fields or ["uniqViews", "uniqContacts", "uniqFavorites"],
        "periodGrouping": period_grouping})


@mcp.tool()
def avito_spendings(date_from: str | None = None, date_to: str | None = None, grouping: str = "day"):
    """Расходы аккаунта по дням/неделям/месяцам: продвижение, размещение, комиссии, прочее.
    Даты YYYY-MM-DD, по умолчанию последние 30 дней. grouping: day, week, month."""
    df, dt = _period(date_from, date_to)
    return avito.req("POST", f"/stats/v2/accounts/{avito.uid}/spendings", json={
        "dateFrom": df, "dateTo": dt, "grouping": grouping,
        "spendingTypes": ["promotion", "presence", "commission", "rest"]})


@mcp.tool()
def avito_calls(date_from: str | None = None, limit: int = 100):
    """Звонки по объявлениям (целевые действия CPA) начиная с даты YYYY-MM-DD (по умолчанию 30 дней)."""
    df, _ = _period(date_from, None)
    return avito.req("POST", "/cpa/v2/callsByTime", json={"dateTimeFrom": f"{df}T00:00:00Z", "limit": limit})


@mcp.tool()
def avito_chats(unread_only: bool = False, limit: int = 50, offset: int = 0, item_ids: list[int] | None = None):
    """Чаты мессенджера Авито. unread_only — только непрочитанные; item_ids — по объявлениям."""
    params = {"limit": min(limit, 100), "offset": offset, "unread_only": str(unread_only).lower()}
    if item_ids:
        params["item_ids"] = ",".join(map(str, item_ids))
    return avito.req("GET", f"/messenger/v2/accounts/{avito.uid}/chats", params=params)


@mcp.tool()
def avito_chat_messages(chat_id: str, limit: int = 50, offset: int = 0):
    """Сообщения одного чата, новые сверху."""
    return avito.req("GET", f"/messenger/v3/accounts/{avito.uid}/chats/{_chat(chat_id)}/messages/",
                     params={"limit": min(limit, 100), "offset": offset})


if os.environ.get("AVITO_ALLOW_WRITE") == "1":
    @mcp.tool()
    def avito_send_message(chat_id: str, text: str):
        """Отправить текстовое сообщение в чат Авито от имени аккаунта."""
        return avito.req("POST", f"/messenger/v1/accounts/{avito.uid}/chats/{_chat(chat_id)}/messages",
                         json={"message": {"text": text}, "type": "text"})

    @mcp.tool()
    def avito_mark_chat_read(chat_id: str):
        """Отметить чат прочитанным."""
        return avito.req("POST", f"/messenger/v1/accounts/{avito.uid}/chats/{_chat(chat_id)}/read")


def main():
    mcp.run()


if __name__ == "__main__":
    main()
