"""Wildberries: 300+ методов seller API из официальной спецификации + готовые инструменты.

WB_TOKEN — токен из кабинета продавца (Настройки → Доступ к API).
WB_TOKEN__<ИМЯ> — дополнительные кабинеты (account="<имя>").
WB_ALLOW_WRITE=1 — запись (ответы на отзывы, карточки, сборочные задания).
WB_ALLOW_MONEY=1 — цены, скидки, реклама, акции.
"""
import base64
import json
import time
from collections import defaultdict
from datetime import date, timedelta

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import http, safety, tools

ENV = "WB_TOKEN"
_client = httpx.Client(timeout=http.TIMEOUT, headers={"User-Agent": http.UA})


def _token(account):
    t = http.account_env(ENV, account)
    if not t:
        raise ToolError(f"Не задан {ENV}{'__' + account.upper() if account else ''}. Токен: кабинет WB → "
                        f"Настройки → Доступ к API.")
    return t


def send(op, url, query=None, body=None, account=None):
    method = op["method"]
    r = http.request(_client, method, url, idempotent=op["level"] == "read", label=f"WB {op['id']}",
                     headers={"Authorization": _token(account)}, params=query,
                     json=body if method != "GET" and body is not None else None)
    http.raise_for(r, f"WB {op['id']}")
    if r.status_code == 204:
        return []
    return http.json_or_text(r)


def _op(method, host, path, level="read"):
    return {"id": path, "method": method, "host": host, "path": path, "level": level}


def setup(mcp):
    tools.register(mcp, "wb", ["wb"], send, "Wildberries", account_var=ENV)

    @mcp.tool()
    def wb_check(account: str | None = None):
        """Проверка подключения к WB: связь, продавец, срок действия токена и режим (чтение/запись)."""
        token = _token(account)
        out = {}
        try:
            payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
            exp = payload.get("exp")
            out["token_expires"] = time.strftime("%Y-%m-%d", time.localtime(exp)) if exp else None
            out["token_days_left"] = int((exp - time.time()) // 86400) if exp else None
            out["token_read_only"] = bool(payload.get("s", 0) & (1 << 30))
        except (IndexError, ValueError):
            out["token"] = "не похож на JWT — проверьте, что скопирован целиком"
        out["seller"] = send(_op("GET", "https://common-api.wildberries.ru", "/api/v1/seller-info"),
                             "https://common-api.wildberries.ru/api/v1/seller-info", account=account)
        out["write_enabled"] = safety.allowed("wb", "write")
        out["money_enabled"] = safety.allowed("wb", "money")
        return tools.finish(out)

    @mcp.tool()
    def wb_cards(text_search: str = "", limit: int = 100, updated_at: str = "", nm_id: int = 0,
                 account: str | None = None):
        """Карточки товаров: nmID, артикул продавца, бренд, предмет, размеры (chrtID, штрихкоды).
        Поиск по артикулу/названию — text_search. Следующая страница: updated_at и nm_id из cursor ответа."""
        cursor = {"limit": min(limit, 100)}
        if updated_at:
            cursor |= {"updatedAt": updated_at, "nmID": nm_id}
        flt = {"withPhoto": -1} | ({"textSearch": text_search} if text_search else {})
        op = _op("POST", "https://content-api.wildberries.ru", "/content/v2/get/cards/list")
        data = send(op, op["host"] + op["path"], body={"settings": {"cursor": cursor, "filter": flt}}, account=account)
        return tools.finish(data, limit)

    @mcp.tool()
    def wb_stocks(nm_ids: list[int] | None = None, seller_warehouses: bool = False, limit: int = 200,
                  account: str | None = None):
        """Остатки по товарам: на складах WB (по умолчанию) или на своих складах (seller_warehouses=true).
        Обновляются раз в 30 минут; нужен токен с категорией «Аналитика»."""
        kind = "seller-warehouses" if seller_warehouses else "wb-warehouses"
        body = {"nmIds": nm_ids} if nm_ids else {}
        if not seller_warehouses:
            body |= {"limit": 1000, "offset": 0}
        op = _op("POST", "https://seller-analytics-api.wildberries.ru", f"/api/analytics/v1/stocks-report/{kind}")
        return tools.finish(send(op, op["host"] + op["path"], body=body, account=account), limit)

    @mcp.tool()
    def wb_sales_report(date_from: str | None = None, date_to: str | None = None, group_by: str = "nm",
                        top: int = 30, account: str | None = None):
        """Сводка продаж за период, посчитанная на сервере (модели не нужно перебирать тысячи строк):
        заказы, выкупы, возвраты, отмены, выручка (к перечислению продавцу), процент выкупа.
        group_by: nm — по товарам, day — по дням, region — по регионам, warehouse — по складам.
        Даты YYYY-MM-DD, по умолчанию последние 7 дней. Данные хранятся 90 дней.
        Лимит WB — 1 запрос в минуту на метод: не вызывайте чаще."""
        dt = date_to or str(date.today())
        df = date_from or str(date.fromisoformat(dt) - timedelta(days=6))
        host = "https://statistics-api.wildberries.ru"
        orders = send(_op("GET", host, "/api/v1/supplier/orders"), host + "/api/v1/supplier/orders",
                      query={"dateFrom": df}, account=account) or []
        sales = send(_op("GET", host, "/api/v1/supplier/sales"), host + "/api/v1/supplier/sales",
                     query={"dateFrom": df}, account=account) or []
        key_of = {"nm": lambda r: f"{r.get('nmId')} {r.get('supplierArticle', '')}".strip(),
                  "day": lambda r: (r.get("date") or "")[:10],
                  "region": lambda r: r.get("regionName") or r.get("oblastOkrugName") or "?",
                  "warehouse": lambda r: r.get("warehouseName") or "?"}.get(group_by)
        if key_of is None:
            raise ToolError("group_by: nm, day, region или warehouse.")
        agg = defaultdict(lambda: defaultdict(float))
        in_range = lambda r: df <= (r.get("date") or "")[:10] <= dt  # noqa: E731
        for r in orders:
            if not in_range(r):
                continue
            a = agg[key_of(r)]
            a["orders"] += 1
            a["orders_sum"] += r.get("priceWithDisc") or 0
            a["cancels"] += 1 if r.get("isCancel") else 0
        for r in sales:
            if not in_range(r):
                continue
            a = agg[key_of(r)]
            if str(r.get("saleID", "")).startswith("R"):
                a["returns"] += 1
                a["payout"] += r.get("forPay") or 0  # у возврата forPay отрицательный
            else:
                a["sales"] += 1
                a["payout"] += r.get("forPay") or 0
                a["sales_sum"] += r.get("priceWithDisc") or 0
        rows = []
        for k, a in agg.items():
            done = a["sales"] + a["returns"]
            rows.append({"key": k, **{n: round(v, 2) for n, v in a.items()},
                         "buyout_pct": round(100 * a["sales"] / done, 1) if done else None})
        rows.sort(key=lambda x: (x["key"] if group_by == "day" else -x.get("payout", 0)))
        total = defaultdict(float)
        for row in rows:
            for n in ("orders", "orders_sum", "cancels", "sales", "sales_sum", "returns", "payout"):
                total[n] += row.get(n, 0)
        return tools.finish({"period": [df, dt], "total": {k: round(v, 2) for k, v in total.items()},
                             "rows": rows if group_by == "day" else rows[:top],
                             "_note": "payout — к перечислению продавцу до вычета логистики и хранения; "
                                      "точные суммы — в отчёте о реализации (wb_search «sales reports»)."}, 400)

    @mcp.tool()
    def wb_feedbacks(kind: str = "feedbacks", is_answered: bool = False, take: int = 30, skip: int = 0,
                     nm_id: int | None = None, account: str | None = None):
        """Отзывы (kind=feedbacks) или вопросы (kind=questions) покупателей, по умолчанию — без ответа.
        Имена покупателей маскируются."""
        if kind not in ("feedbacks", "questions"):
            raise ToolError("kind: feedbacks или questions.")
        q = {"isAnswered": str(is_answered).lower(), "take": min(take, 5000), "skip": skip, "order": "dateDesc"}
        if nm_id:
            q["nmId"] = nm_id
        op = _op("GET", "https://feedbacks-api.wildberries.ru", f"/api/v1/{kind}")
        return tools.finish(send(op, op["host"] + op["path"], query=q, account=account), take)

    @mcp.tool()
    def wb_answer(item_id: str, text: str, kind: str = "feedback", confirm: bool = False,
                  account: str | None = None):
        """Ответить на отзыв (kind=feedback) или вопрос (kind=question). Ответ публикуется на витрине.
        Нужен WB_ALLOW_WRITE=1 и confirm=true после того, как пользователь одобрил текст."""
        try:
            safety.check("wb", "write", confirm)
        except safety.Blocked as e:
            raise ToolError(str(e)) from None
        host = "https://feedbacks-api.wildberries.ru"
        if kind == "feedback":
            op = _op("POST", host, "/api/v1/feedbacks/answer", "write")
            body = {"id": item_id, "text": text}
        elif kind == "question":
            op = _op("PATCH", host, "/api/v1/questions", "write")
            body = {"id": item_id, "answer": {"text": text}, "state": "wbRu"}
        else:
            raise ToolError("kind: feedback или question.")
        return send(op, host + op["path"], body=body, account=account) or {"ok": True}
