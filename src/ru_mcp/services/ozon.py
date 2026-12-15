"""Ozon: Seller API (500 методов) и Performance API (реклама) из официальных спецификаций.

OZON_CLIENT_ID, OZON_API_KEY — кабинет продавца → Настройки → Seller API.
OZON_PERF_CLIENT_ID, OZON_PERF_CLIENT_SECRET — для рекламы (кабинет → Реклама → API), необязательно.
Несколько кабинетов: те же переменные с суффиксом __<ИМЯ> (account="<имя>").
OZON_ALLOW_WRITE=1 — запись; OZON_ALLOW_MONEY=1 — цены, акции, стратегии, реклама.
"""
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import http, safety, tools

SELLER = "https://api-seller.ozon.ru"
PERF = "https://api-performance.ozon.ru"
_client = httpx.Client(timeout=http.TIMEOUT, headers={"User-Agent": http.UA})
_perf_tokens: dict[str, tuple[str, float]] = {}


def _need(name, account):
    v = http.account_env(name, account)
    if not v:
        raise ToolError(f"Не задан {name}{'__' + account.upper() if account else ''}.")
    return v


def _perf_token(account):
    key = account or ""
    tok, exp = _perf_tokens.get(key, ("", 0.0))
    if tok and time.time() < exp - 60:
        return tok
    r = http.request(_client, "POST", PERF + "/api/client/token", idempotent=True, label="Ozon Performance token",
                     json={"client_id": _need("OZON_PERF_CLIENT_ID", account),
                           "client_secret": _need("OZON_PERF_CLIENT_SECRET", account),
                           "grant_type": "client_credentials"})
    http.raise_for(r, "Ozon Performance token")
    j = r.json()
    _perf_tokens[key] = (j["access_token"], time.time() + j.get("expires_in", 1800))
    return j["access_token"]


def send(op, url, query=None, body=None, account=None):
    if url.startswith(PERF):
        headers = {"Authorization": "Bearer " + _perf_token(account)}
    else:
        headers = {"Client-Id": _need("OZON_CLIENT_ID", account), "Api-Key": _need("OZON_API_KEY", account)}
    method = op["method"]
    if method == "POST" and body is None:
        body = {}
    r = http.request(_client, method, url, idempotent=op["level"] == "read", label=f"Ozon {op['path']}",
                     headers=headers, params=query, json=body if method != "GET" else None)
    http.raise_for(r, f"Ozon {op['path']}")
    return http.json_or_text(r)


def post(path, body, account=None):
    return send({"method": "POST", "level": "read", "path": path}, SELLER + path, body=body, account=account)


def _iso(d, days_back):
    if d:
        return d if "T" in d else f"{d}T00:00:00Z"
    return (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ids(offer_ids, product_ids):
    f = {}
    if offer_ids:
        f["offer_id"] = offer_ids
    if product_ids:
        f["product_id"] = [str(i) for i in product_ids]
    return f


def _amount(x):
    try:
        return float((x or {}).get("amount") or 0)
    except (TypeError, ValueError):
        return 0.0


def setup(mcp):
    tools.register(mcp, "ozon", ["ozon", "ozon_perf"], send, "Ozon (Seller и Performance)",
                   account_var="OZON_API_KEY")

    @mcp.tool()
    def ozon_check(account: str | None = None):
        """Проверка подключения к Ozon: роли API-ключа и доступные ему методы, срок действия ключа,
        доступ к рекламному API, включённые режимы записи."""
        roles = post("/v1/roles", {}, account)
        out = {"roles": [{"name": r.get("name"), "methods": len(r.get("methods") or [])}
                         for r in roles.get("roles", [])],
               "expires_at": roles.get("expires_at"),
               "write_enabled": safety.allowed("ozon", "write"), "money_enabled": safety.allowed("ozon", "money")}
        if http.account_env("OZON_PERF_CLIENT_ID", account):
            try:
                _perf_token(account)
                out["performance_api"] = "ok"
            except ToolError as e:
                out["performance_api"] = str(e)
        else:
            out["performance_api"] = "не настроен (OZON_PERF_CLIENT_ID/SECRET)"
        return out

    @mcp.tool()
    def ozon_products(offer_ids: list[str] | None = None, product_ids: list[int] | None = None,
                      visibility: str = "ALL", limit: int = 100, last_id: str = "", account: str | None = None):
        """Товары одним вызовом: список + карточки (название, offer_id, sku, цены, статус, остатки).
        Без фильтров — все товары постранично (last_id из ответа). visibility: ALL, VISIBLE, INVISIBLE,
        EMPTY_STOCK, ARCHIVED и др."""
        lst = post("/v3/product/list", {"filter": _ids(offer_ids, product_ids) or {"visibility": visibility},
                                        "last_id": last_id, "limit": min(limit, 1000)}, account)
        res = lst.get("result", lst)
        ids = [str(i["product_id"]) for i in res.get("items", [])]
        info = post("/v3/product/info/list", {"product_id": ids}, account) if ids else {"items": []}
        items = [{k: it.get(k) for k in ("id", "offer_id", "sku", "name", "price", "old_price", "min_price",
                                          "currency_code", "statuses", "stocks", "is_archived", "barcodes",
                                          "created_at", "updated_at")} for it in info.get("items", [])]
        return tools.finish({"items": items, "total": res.get("total"), "last_id": res.get("last_id")}, limit)

    @mcp.tool()
    def ozon_stocks(offer_ids: list[str] | None = None, product_ids: list[int] | None = None,
                    visibility: str = "ALL", limit: int = 100, cursor: str = "", account: str | None = None):
        """Остатки FBS и FBO по товарам: present — есть, reserved — в резерве. Пагинация через cursor."""
        f = _ids(offer_ids, product_ids) | {"visibility": visibility}
        return tools.finish(post("/v4/product/info/stocks", {"filter": f, "limit": min(limit, 1000),
                                                             "cursor": cursor}, account), limit)

    @mcp.tool()
    def ozon_postings(scheme: str = "fbs", since: str | None = None, to: str | None = None,
                      statuses: list[str] | None = None, limit: int = 50, cursor: str = "",
                      account: str | None = None):
        """Отправления: scheme=fbs (свой склад) или fbo (склад Ozon). since/to — YYYY-MM-DD или ISO,
        по умолчанию последние 7 дней. statuses: awaiting_packaging, awaiting_deliver, delivering,
        delivered, cancelled и др. Пагинация — cursor из ответа. Данные покупателей маскируются."""
        f = {"since": _iso(since, 7), "to": _iso(to, 0)} | ({"statuses": statuses} if statuses else {})
        path = {"fbs": "/v4/posting/fbs/list", "fbo": "/v3/posting/fbo/list"}.get(scheme)
        if not path:
            raise ToolError("scheme: fbs или fbo.")
        return tools.finish(post(path, {"filter": f, "limit": min(limit, 100), "cursor": cursor, "sort_dir": "DESC",
                                        "with": {"analytics_data": True, "financial_data": True}}, account), limit)

    @mcp.tool()
    def ozon_analytics(date_from: str | None = None, date_to: str | None = None, metrics: list[str] | None = None,
                       dimension: list[str] | None = None, limit: int = 100, account: str | None = None):
        """Аналитика продаж (не глубже 3 месяцев; Ozon: раз в минуту, 50 раз в день).
        metrics (до 14): revenue, ordered_units, delivered_units, returns, cancellations, hits_view,
        hits_tocart, session_view, conv_tocart, adv_sum_all, position_category, postings.
        dimension: day, week, month, sku, spu, category1, brand."""
        to = date_to or str(date.today())
        return tools.finish(post("/v1/analytics/data", {
            "date_from": date_from or str(date.fromisoformat(to) - timedelta(days=29)), "date_to": to,
            "metrics": metrics or ["revenue", "ordered_units", "hits_view", "conv_tocart"],
            "dimension": dimension or ["day"], "limit": min(limit, 1000), "offset": 0}, account), limit)

    @mcp.tool()
    def ozon_finance_summary(date_from: str | None = None, date_to: str | None = None, account: str | None = None):
        """Финансы за период (до 31 дня), посчитанные на сервере по начислениям Ozon: продажи, комиссия,
        доставка и услуги, итог к выплате, разбивка по типам начислений и по дням.
        Даты YYYY-MM-DD, по умолчанию последние 7 дней."""
        dt = date.fromisoformat(date_to) if date_to else date.today() - timedelta(days=1)
        df = date.fromisoformat(date_from) if date_from else dt - timedelta(days=6)
        if (dt - df).days > 30:
            raise ToolError("Не больше 31 дня за вызов.")
        by_cat, by_day = defaultdict(float), {}
        sales = commission = delivery = 0.0
        d = df
        while d <= dt:
            last_id, day_total, pages = "", 0.0, 0
            while True:
                page = post("/v1/finance/accrual/by-day", {"date": str(d), "last_id": last_id}, account)
                for a in page.get("accruals", []):
                    amt = _amount(a.get("total_amount"))
                    day_total += amt
                    by_cat[a.get("accrued_category") or "?"] += amt
                    for p in (a.get("posting") or {}).get("products", []) or []:
                        c = p.get("commission") or {}
                        sales += _amount(c.get("sale_amount"))
                        commission += _amount(c.get("commission"))
                        delivery += _amount((p.get("delivery") or {}).get("total_accrued"))
                last_id, pages = page.get("last_id") or "", pages + 1
                if not last_id or pages >= 50:
                    break
            by_day[str(d)] = round(day_total, 2)
            d += timedelta(days=1)
        return {"period": [str(df), str(dt)], "total_accrued": round(sum(by_day.values()), 2),
                "sales_amount": round(sales, 2), "commission": round(commission, 2),
                "delivery_services": round(delivery, 2),
                "by_category": {k: round(v, 2) for k, v in sorted(by_cat.items(), key=lambda x: x[1])},
                "by_day": by_day}
