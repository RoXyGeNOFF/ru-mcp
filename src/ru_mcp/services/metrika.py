"""Яндекс Метрика: счётчики, цели, отчёты и сводка по источникам. Только чтение.

YANDEX_METRIKA_TOKEN — OAuth-токен с правом metrika:read (можно тот же, что у Директа, если у приложения
оба доступа; без YANDEX_METRIKA_TOKEN берётся YANDEX_DIRECT_TOKEN).
Несколько аккаунтов: YANDEX_METRIKA_TOKEN__<ИМЯ> (account="<имя>").
"""
import re
from datetime import date, timedelta

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import http, tools

API = "https://api-metrika.yandex.net"
_client = httpx.Client(timeout=http.TIMEOUT, headers={"User-Agent": http.UA})
METRIC = re.compile(r"[\w:,\s\-()<>=!@'.*/]+")


def _token(account):
    t = http.account_env("YANDEX_METRIKA_TOKEN", account) or http.account_env("YANDEX_DIRECT_TOKEN", account)
    if not t:
        raise ToolError("Не задан YANDEX_METRIKA_TOKEN (OAuth-токен с правом metrika:read).")
    return t


def get(path, query=None, account=None):
    r = http.request(_client, "GET", API + path, idempotent=True, label=f"Метрика {path}",
                     headers={"Authorization": "OAuth " + _token(account)}, params=query)
    http.raise_for(r, f"Метрика {path}")
    return r.json()


def _period(date_from, date_to, days=30):
    to = date_to or str(date.today() - timedelta(days=1))
    return date_from or str(date.fromisoformat(to) - timedelta(days=days - 1)), to


def _num(x):
    if isinstance(x, float):
        return int(x) if x.is_integer() else round(x, 2)
    return x


def _table(res):
    """Ответ /stat/v1/data → плоские строки {измерения..., метрики...} + итоги."""
    q = res.get("query", {})
    dims = [d.split(":")[-1] for d in q.get("dimensions", [])]
    mets = [m.split(":")[-1] for m in q.get("metrics", [])]
    rows = []
    for row in res.get("data", []):
        r = {d: (v.get("name") or v.get("id")) for d, v in zip(dims, row.get("dimensions", []))}
        r |= {m: _num(x) for m, x in zip(mets, row.get("metrics", []))}
        rows.append(r)
    totals = {m: _num(x) for m, x in zip(mets, res.get("totals", []))}
    out = {"rows": rows, "totals": totals, "total_rows": res.get("total_rows")}
    if res.get("sampled"):
        out["_note"] = f"Данные по выборке {res.get('sample_share')} — для точности укажите accuracy=full."
    return out


def setup(mcp):
    @mcp.tool()
    def metrika_counters(account: str | None = None):
        """Счётчики Метрики, доступные токену: id, название, сайт, статус."""
        res = get("/management/v1/counters", {"per_page": 1000}, account)
        return tools.finish([{k: c.get(k) for k in ("id", "name", "site", "status", "permission")}
                             for c in res.get("counters", [])], 300)

    @mcp.tool()
    def metrika_goals(counter_id: int, account: str | None = None):
        """Цели счётчика: id (нужен для конверсий и для отчётов Директа), название, тип."""
        res = get(f"/management/v1/counter/{int(counter_id)}/goals", None, account)
        return [{k: g.get(k) for k in ("id", "name", "type", "is_retargeting")} for g in res.get("goals", [])]

    @mcp.tool()
    def metrika_report(counter_id: int, metrics: str = "ym:s:visits,ym:s:users,ym:s:bounceRate,ym:s:pageDepth",
                       dimensions: str = "", date_from: str | None = None, date_to: str | None = None,
                       filters: str = "", sort: str = "", limit: int = 100, accuracy: str = "",
                       account: str | None = None):
        """Любой отчёт Метрики (API отчётов /stat/v1/data). Даты YYYY-MM-DD, по умолчанию 30 дней до вчера.
        metrics через запятую: ym:s:visits, ym:s:users, ym:s:bounceRate, ym:s:avgVisitDurationSeconds,
        ym:s:goal<ID>conversionRate, ym:s:goal<ID>reaches, ym:s:pageviews.
        dimensions: ym:s:lastTrafficSource, ym:s:lastSearchEngine, ym:s:lastUTMSource, ym:s:lastUTMCampaign,
        ym:s:lastDirectClickOrder, ym:s:regionCity, ym:s:deviceCategory, ym:s:startURL, ym:s:date.
        filters: "ym:s:lastTrafficSource=='ad'". sort: "-ym:s:visits". accuracy=full — без выборки."""
        for name, v in (("metrics", metrics), ("dimensions", dimensions), ("filters", filters), ("sort", sort)):
            if v and not METRIC.fullmatch(v):
                raise ToolError(f"Недопустимые символы в {name}.")
        df, dt = _period(date_from, date_to)
        q = {"ids": int(counter_id), "metrics": metrics, "date1": df, "date2": dt, "limit": max(1, min(limit, 10000))}
        for k, v in (("dimensions", dimensions), ("filters", filters), ("sort", sort), ("accuracy", accuracy)):
            if v:
                q[k] = v
        return tools.finish({"period": [df, dt], **_table(get("/stat/v1/data", q, account))}, limit)

    @mcp.tool()
    def metrika_sources_summary(counter_id: int, goal_id: int | None = None, date_from: str | None = None,
                                date_to: str | None = None, account: str | None = None):
        """Сводка по источникам трафика: визиты, посетители, отказы, глубина и (с goal_id) достижения
        и конверсия цели — по типам источников и по рекламным кампаниям Директа. По умолчанию 30 дней."""
        df, dt = _period(date_from, date_to)
        mets = "ym:s:visits,ym:s:users,ym:s:bounceRate,ym:s:pageDepth"
        if goal_id:
            mets += f",ym:s:goal{int(goal_id)}reaches,ym:s:goal{int(goal_id)}conversionRate"
        base = {"ids": int(counter_id), "metrics": mets, "date1": df, "date2": dt, "sort": "-ym:s:visits"}
        by_source = _table(get("/stat/v1/data", base | {"dimensions": "ym:s:lastTrafficSource", "limit": 20}, account))
        by_direct = _table(get("/stat/v1/data", base | {"dimensions": "ym:s:lastDirectClickOrder", "limit": 30,
                                                       "filters": "ym:s:lastTrafficSource=='ad'"}, account))
        return tools.finish({"period": [df, dt], "by_source": by_source, "by_direct_campaign": by_direct}, 50)
