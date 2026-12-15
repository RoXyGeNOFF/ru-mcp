"""Авито: объявления, статистика, расходы, мессенджер, заказы, отзывы, автозагрузка.

AVITO_CLIENT_ID, AVITO_CLIENT_SECRET — https://www.avito.ru/professionals/api
Несколько аккаунтов: те же переменные с суффиксом __<ИМЯ> (account="<имя>").
AVITO_ALLOW_WRITE=1 — сообщения, ответы на отзывы, заказы; AVITO_ALLOW_MONEY=1 — цены и продвижение.
"""
import time
from datetime import date, timedelta

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import catalog, http, safety, tools

API = "https://api.avito.ru"
_client = httpx.Client(timeout=http.TIMEOUT, headers={"User-Agent": http.UA})
_tokens: dict[str, tuple[str, float]] = {}
_uids: dict[str, int] = {}


def _token(account):
    key = account or ""
    tok, exp = _tokens.get(key, ("", 0.0))
    if tok and time.time() < exp - 60:
        return tok
    cid, secret = http.account_env("AVITO_CLIENT_ID", account), http.account_env("AVITO_CLIENT_SECRET", account)
    if not cid or not secret:
        raise ToolError("Не заданы AVITO_CLIENT_ID и AVITO_CLIENT_SECRET (avito.ru/professionals/api).")
    r = http.request(_client, "POST", API + "/token", idempotent=True, label="Авито token",
                     data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret})
    http.raise_for(r, "Авито token")
    j = r.json()
    if "access_token" not in j:
        raise ToolError("Авито не выдал токен — проверьте ключи.")
    _tokens[key] = (j["access_token"], time.time() + j.get("expires_in", 3600))
    return j["access_token"]


def send(op, url, query=None, body=None, account=None):
    method = op["method"]
    r = http.request(_client, method, url, idempotent=op["level"] == "read" or method == "GET",
                     label=f"Авито {op['path']}", headers={"Authorization": "Bearer " + _token(account)},
                     params=query, json=body if method != "GET" and body is not None else None)
    http.raise_for(r, f"Авито {op['path']}")
    return http.json_or_text(r)


def _get(path, account=None, **query):
    return send({"method": "GET", "level": "read", "path": path}, API + path, query=query or None, account=account)


def _post(path, body, account=None, level="read"):
    return send({"method": "POST", "level": level, "path": path}, API + path, body=body, account=account)


def uid(account=None) -> int:
    key = account or ""
    if key not in _uids:
        _uids[key] = _get("/core/v1/accounts/self", account)["id"]
    return _uids[key]


def _fill(op, params, account):
    if "{user_id}" in op["path"] and "user_id" not in params:
        params["user_id"] = uid(account)
    return params


def _chat(chat_id: str) -> str:
    if not catalog.PATH_VALUE.fullmatch(chat_id) or ".." in chat_id:
        raise ToolError("Некорректный chat_id")
    return chat_id


def _period(date_from, date_to, days=30):
    to = date_to or str(date.today())
    return date_from or str(date.fromisoformat(to) - timedelta(days=days - 1)), to


def setup(mcp):
    tools.register(mcp, "avito", ["avito"], send, "Авито", account_var="AVITO_CLIENT_ID", fill_path=_fill,
                   extra_help=" user_id подставляется автоматически.")

    @mcp.tool()
    def avito_check(account: str | None = None):
        """Проверка подключения к Авито: профиль, баланс кошелька (real — деньги, bonus — бонусы),
        включённые режимы записи."""
        me = _get("/core/v1/accounts/self", account)
        _uids[account or ""] = me["id"]
        return tools.finish({"profile": me, "balance": _get(f"/core/v1/accounts/{me['id']}/balance/", account),
                             "write_enabled": safety.allowed("avito", "write"),
                             "money_enabled": safety.allowed("avito", "money")})

    @mcp.tool()
    def avito_items(status: str = "active", page: int = 1, per_page: int = 50, category: int | None = None,
                    account: str | None = None):
        """Объявления. status: active, old, removed, blocked, rejected (можно через запятую). per_page до 100."""
        q = {"status": status, "page": page, "per_page": min(per_page, 100)} | ({"category": category} if category else {})
        return tools.finish(_get("/core/v1/items", account, **q), per_page)

    @mcp.tool()
    def avito_report(date_from: str | None = None, date_to: str | None = None, top: int = 30,
                     account: str | None = None):
        """Эффективность за период, посчитанная на сервере: просмотры, контакты, избранное и конверсия
        по каждому активному объявлению; расходы по типам и цена контакта (CPL).
        Даты YYYY-MM-DD, по умолчанию последние 30 дней (глубина статистики — 270 дней)."""
        df, dt = _period(date_from, date_to)
        user = uid(account)
        items, page = [], 1
        while page <= 10:
            res = _get("/core/v1/items", account, status="active", per_page=100, page=page).get("resources", [])
            items += res
            if len(res) < 100:
                break
            page += 1
        titles = {i["id"]: i.get("title") for i in items}
        rows = {}
        ids = list(titles)
        for i in range(0, len(ids), 200):
            st = _post(f"/stats/v1/accounts/{user}/items", {
                "dateFrom": df, "dateTo": dt, "itemIds": ids[i:i + 200], "periodGrouping": "month",
                "fields": ["uniqViews", "uniqContacts", "uniqFavorites"]}, account)
            for it in (st.get("result") or {}).get("items", []):
                agg = rows.setdefault(it["itemId"], {"views": 0, "contacts": 0, "favorites": 0})
                for s in it.get("stats", []):
                    agg["views"] += s.get("uniqViews", 0)
                    agg["contacts"] += s.get("uniqContacts", 0)
                    agg["favorites"] += s.get("uniqFavorites", 0)
        spend = _post(f"/stats/v2/accounts/{user}/spendings", {
            "dateFrom": df, "dateTo": dt, "grouping": "month",
            "spendingTypes": ["promotion", "presence", "commission", "rest"]}, account)
        # Формат (проверен на живом аккаунте 16.12.2026): groupings[].spendings[] = {slug, value, services[]},
        # value — в рублях (не в копейках, как пишут в некоторых обёртках)
        by_type, by_service = {}, {}
        for g in (spend.get("result") or {}).get("groupings", []) or []:
            for sp in g.get("spendings", []) or []:
                by_type[sp.get("slug")] = by_type.get(sp.get("slug"), 0) + (sp.get("value") or 0)
                for sv in sp.get("services", []) or []:
                    by_service[sv.get("slug")] = by_service.get(sv.get("slug"), 0) + (sv.get("value") or 0)
        spent = round(sum(by_type.values()), 2) if by_type else None
        table = sorted(({"item_id": k, "title": titles.get(k), **v,
                         "conv_pct": round(100 * v["contacts"] / v["views"], 2) if v["views"] else None}
                        for k, v in rows.items()), key=lambda r: -r["contacts"])
        contacts = sum(r["contacts"] for r in table)
        return tools.finish({
            "period": [df, dt], "active_items": len(items),
            "total": {"views": sum(r["views"] for r in table), "contacts": contacts,
                      "favorites": sum(r["favorites"] for r in table),
                      "spent_rub": spent, "cost_per_contact_rub": round(spent / contacts, 2) if spent and contacts else None},
            "spend_by_type_rub": {k: round(v, 2) for k, v in by_type.items()},
            "spend_by_service_rub": {k: round(v, 2) for k, v in sorted(by_service.items(), key=lambda x: -x[1])},
            "top_items": table[:top], "no_contacts": [r["item_id"] for r in table if not r["contacts"]][:50],
            "_note": "contacts — уникальные контакты из статистики объявлений (без звонков по подменным номерам "
                     "и чатов вне объявлений). presence — размещение/клики, promotion — услуги продвижения."}, 200)

    @mcp.tool()
    def avito_chats(unread_only: bool = True, limit: int = 30, offset: int = 0, item_ids: list[int] | None = None,
                    account: str | None = None):
        """Чаты мессенджера (по умолчанию непрочитанные). Имена и телефоны собеседников маскируются."""
        q = {"limit": min(limit, 100), "offset": offset, "unread_only": str(unread_only).lower()}
        if item_ids:
            q["item_ids"] = ",".join(map(str, item_ids))
        return tools.finish(_get(f"/messenger/v2/accounts/{uid(account)}/chats", account, **q), limit)

    @mcp.tool()
    def avito_chat_messages(chat_id: str, limit: int = 50, offset: int = 0, account: str | None = None):
        """Сообщения одного чата, новые сверху. Чат прочитанным не помечается."""
        return tools.finish(_get(f"/messenger/v3/accounts/{uid(account)}/chats/{_chat(chat_id)}/messages/", account,
                                 limit=min(limit, 100), offset=offset), limit)

    @mcp.tool()
    def avito_send_message(chat_id: str, text: str, confirm: bool = False, account: str | None = None):
        """Отправить сообщение в чат от имени аккаунта. Нужен AVITO_ALLOW_WRITE=1 и confirm=true
        после того, как пользователь одобрил текст."""
        try:
            safety.check("avito", "write", confirm)
        except safety.Blocked as e:
            raise ToolError(str(e)) from None
        return _post(f"/messenger/v1/accounts/{uid(account)}/chats/{_chat(chat_id)}/messages",
                     {"message": {"text": text}, "type": "text"}, account, level="write")
