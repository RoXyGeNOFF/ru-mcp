"""Мета-инструменты поверх каталога: {svc}_search, {svc}_describe, {svc}_call.

Три инструмента дают доступ ко всем сотням методов API, не раздувая контекст модели
описаниями каждого метода (как это делают серверы «один метод = один инструмент»).
"""
from typing import Any, Callable

from mcp.server.mcpserver.exceptions import ToolError

from . import catalog, output, privacy, safety

LEVEL_RU = {"read": "чтение", "write": "запись", "destructive": "удаление/отмена", "money": "деньги"}


def finish(data, max_items: int = 50):
    """Общий конвейер ответа: маскирование ПДн → чистка пустого → лимиты."""
    return output.fit(output.cap_lists(output.prune(privacy.scrub(data)), max(1, min(max_items, 500))))


def _cursor(resp) -> tuple[str | None, Any]:
    for holder in (resp, resp.get("result") if isinstance(resp, dict) else None):
        if isinstance(holder, dict):
            for key in ("last_id", "cursor"):
                if holder.get(key):
                    return key, holder[key]
    return None, None


def _merge(acc, resp):
    """Склеивает страницы: первый список в ответе (или в result) дописывается к накопленному."""
    def first_list(d):
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, list):
                    return d, k
            if isinstance(d.get("result"), dict):
                return first_list(d["result"])
        return None, None
    a_holder, a_key = first_list(acc)
    b_holder, b_key = first_list(resp)
    if a_holder is not None and b_holder is not None and a_key == b_key:
        a_holder[a_key].extend(b_holder[b_key])


def register(mcp, svc: str, catalogs: list[str], send: Callable[..., Any], title: str,
             account_var: str | None = None, extra_help: str = "",
             fill_path: Callable[[dict, dict, str | None], dict] | None = None) -> None:
    """svc — префикс инструментов (wb, ozon, avito); send(op, url, query, body, account) → данные."""

    def _find(op_id: str) -> tuple[str, dict]:
        errors = []
        for name in catalogs:
            try:
                return name, catalog.get(name, op_id)
            except ToolError as e:
                errors.append(str(e))
        raise ToolError(errors[0])

    @mcp.tool(name=f"{svc}_search", description=(
        f"Поиск метода {title} API по задаче, по-русски или по-английски: «остатки на складах», "
        f"«ответить на отзыв», «отчёт о реализации». Возвращает id метода, уровень риска "
        f"(read — чтение, write — запись, destructive — удаление/отмена, money — деньги) и описание. "
        f"Дальше: {svc}_describe → {svc}_call.{extra_help}"))
    def search(query: str, limit: int = 15, include_deprecated: bool = False):
        found = []
        for name in catalogs:
            found += catalog.search(name, query, limit, include_deprecated)
        return found[:limit] or {"_note": "Ничего не найдено. Попробуйте другие слова или английский термин."}

    @mcp.tool(name=f"{svc}_describe", description=(
        f"Полное описание метода {title} API: параметры пути и запроса, схема тела, уровень риска и что "
        f"нужно для вызова. operation — id из {svc}_search или «POST /путь»."))
    def describe(operation: str):
        _, o = _find(operation)
        d = dict(o)
        d["how_to_call"] = {
            "read": "Вызывайте сразу.",
            "write": f"Нужен {svc.upper()}_ALLOW_WRITE=1 при запуске сервера и confirm=true после согласия пользователя.",
            "destructive": f"Нужен {svc.upper()}_ALLOW_WRITE=1 и confirm=true. Действие необратимо — "
                           f"сначала покажите пользователю, что будет удалено или отменено.",
            "money": f"Выключено, пока человек не запустит сервер с {svc.upper()}_ALLOW_WRITE=1 и {svc.upper()}_ALLOW_MONEY=1. "
                     f"Затем — confirm=true после явного согласия на сумму.",
        }[o["level"]]
        return d

    @mcp.tool(name=f"{svc}_call", description=(
        f"Вызов любого метода {title} API из каталога. operation — id из {svc}_search. "
        f"path_params — параметры пути, query — параметры строки запроса, body — JSON-тело. "
        f"Чтение выполняется сразу; запись/удаление/деньги — только если разрешены при запуске сервера "
        f"и с confirm=true после согласия пользователя. max_items — сколько элементов списков вернуть. "
        f"pages — сколько страниц собрать для методов с last_id/cursor (до 10)."
        + (" account — имя кабинета, если их несколько." if account_var else "")))
    def call(operation: str, path_params: dict | None = None, query: dict | None = None,
             body: dict | list | None = None, confirm: bool = False, max_items: int = 50,
             pages: int = 1, account: str | None = None):
        _, o = _find(operation)
        try:
            safety.check(svc, o["level"], confirm)
        except safety.Blocked as e:
            raise ToolError(str(e)) from None
        if fill_path:
            path_params = fill_path(o, dict(path_params or {}), account)
        url = catalog.build_url(o, path_params)
        resp = send(o, url, query, body, account)
        if pages > 1 and o["level"] == "read" and isinstance(body, dict):
            for _ in range(min(pages, 10) - 1):
                key, value = _cursor(resp)
                if not key:
                    break
                nxt = send(o, url, query, {**body, key: value}, account)
                _merge(resp, nxt)
                k2, v2 = _cursor(nxt)
                if not k2 or v2 == value:
                    break
                if isinstance(resp, dict):
                    holder = resp["result"] if isinstance(resp.get("result"), dict) and key in resp["result"] else resp
                    holder[key] = v2
        return finish(resp, max_items)

    if account_var:
        from .http import accounts

        @mcp.tool(name=f"{svc}_accounts", description=f"Список настроенных кабинетов {title} (для параметра account).")
        def list_accounts():
            return accounts(account_var) or {"_note": f"Не задан {account_var}."}
