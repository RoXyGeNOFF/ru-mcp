"""MCP-сервер для 1С:Предприятие через стандартный интерфейс OData.

Переменные окружения:
  ONEC_ODATA_URL — например http://server/base/odata/standard.odata
  ONEC_USER, ONEC_PASSWORD — пользователь 1С с правами на нужные объекты
  ONEC_ALLOW_WRITE=1 — включить создание/изменение объектов и проведение документов.
  ONEC_VERIFY_TLS=0 — не проверять сертификат (самоподписанный на сервере 1С).

В 1С публикация OData включается в конфигураторе: Администрирование → Публикация на веб-сервере,
затем состав объектов задаётся обработкой «Настройка автоматического REST-сервиса»
(или методом УстановитьСоставСтандартногоИнтерфейсаOData).
"""
import os
import re
import defusedxml.ElementTree as ET
from functools import lru_cache
from urllib.parse import quote

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("onec")
http = httpx.Client(
    base_url=os.environ.get("ONEC_ODATA_URL", "").rstrip("/") + "/",
    auth=(os.environ.get("ONEC_USER", ""), os.environ.get("ONEC_PASSWORD", "")),
    verify=os.environ.get("ONEC_VERIFY_TLS", "1") != "0", timeout=120)

GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


NAME = re.compile(r"[^\W\d]\w*")
PERIOD = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?")


def _name(name: str) -> str:
    """Имя объекта 1С идёт в путь URL: только буквы/цифры/_ и только опубликованные наборы."""
    if not NAME.fullmatch(name):
        raise ToolError(f"Некорректное имя объекта: {name!r}")
    _, sets = _metadata()
    if name not in sets:
        raise ToolError(f"{name} не опубликован в OData. Список — onec_entities")
    return quote(name, safe="")


def req(method: str, path: str, params: dict | None = None, **kw):
    """path уже собран из проверенных и закодированных частей."""
    p = {"$format": "json"} | (params or {})
    r = http.request(method, path, params=p, **kw)
    if r.status_code >= 400:
        raise ToolError(f"1С {r.status_code} {method} {path}: {r.text[:800]}")
    return r.json() if r.content else {"ok": True}


@lru_cache(maxsize=1)
def _metadata():
    r = http.get("$metadata")
    if r.status_code >= 400:
        raise ToolError(f"1С {r.status_code} $metadata: {r.text[:500]}")
    root = ET.fromstring(r.content)
    types, sets = {}, []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "EntityType":
            types[el.get("Name")] = [(p.get("Name"), p.get("Type")) for p in el
                                     if p.tag.split("}")[-1] in ("Property", "NavigationProperty")]
        elif tag == "EntitySet":
            sets.append(el.get("Name"))
    return types, sets


def _key(entity: str, guid: str) -> str:
    if not GUID.match(guid):
        raise ToolError("guid должен быть Ref_Key вида 00000000-0000-0000-0000-000000000000")
    return f"{_name(entity)}(guid'{guid}')"


@mcp.tool()
def onec_entities(search: str = "", prefix: str = ""):
    """Список опубликованных объектов 1С. prefix: Catalog_, Document_, InformationRegister_,
    AccumulationRegister_, AccountingRegister_, ChartOfAccounts_, Enum_. search — часть имени."""
    _, sets = _metadata()
    found = [s for s in sets if s.startswith(prefix) and search.lower() in s.lower()]
    return {"total": len(found), "entities": found[:500]}


@mcp.tool()
def onec_fields(entity: str):
    """Поля объекта (имя и тип), например Catalog_Номенклатура или Document_РеализацияТоваровУслуг."""
    types, _ = _metadata()
    if entity not in types:
        close = [t for t in types if entity.lower() in t.lower()][:20]
        raise ToolError(f"Нет типа {entity}. Похожие: {close}")
    return {"entity": entity, "fields": types[entity]}


@mcp.tool()
def onec_query(entity: str, filter: str = "", select: str = "", orderby: str = "", expand: str = "",
               top: int = 50, skip: int = 0):
    """Выборка из 1С (OData). entity — имя набора, например Catalog_Контрагенты.
    filter — OData-фильтр: "Description eq 'ООО Ромашка'", "substringof('Ромаш', Description)",
    "Date ge datetime'2026-01-01T00:00:00' and Posted eq true", "DeletionMark eq false".
    select — поля через запятую; expand — раскрыть ссылки (например Контрагент)."""
    params = {"$top": min(top, 1000), "$skip": skip}
    for k, v in (("$filter", filter), ("$select", select), ("$orderby", orderby), ("$expand", expand)):
        if v:
            params[k] = v
    r = req("GET", _name(entity), params)
    return {"count": len(r.get("value", [])), "value": r.get("value", r)}


@mcp.tool()
def onec_get(entity: str, guid: str, expand: str = ""):
    """Один объект по Ref_Key (GUID)."""
    return req("GET", _key(entity, guid), {"$expand": expand} if expand else None)


@mcp.tool()
def onec_register_balance(register: str, period: str = "", condition: str = "", select: str = "",
                          top: int = 200):
    """Остатки регистра накопления (виртуальная таблица Balance).
    register — например AccumulationRegister_ТоварыНаСкладах.
    period — дата YYYY-MM-DD или YYYY-MM-DDTHH:MM:SS (пусто — на текущий момент).
    condition — условие на измерения в синтаксисе OData, например "Склад_Key eq guid'…'"."""
    args = []
    if period:
        if not PERIOD.fullmatch(period):
            raise ToolError("period: YYYY-MM-DD или YYYY-MM-DDTHH:MM:SS")
        args.append(f"Period=datetime'{period if 'T' in period else period + 'T23:59:59'}'")
    if condition:
        if re.search(r"[/\\?#]", condition):
            raise ToolError("В condition недопустимы символы / \\ ? #")
        args.append("Condition='" + quote(condition.replace("'", "''"), safe="'=_-:.,() ").replace(" ", "%20") + "'")
    params = {"$top": top}
    if select:
        params["$select"] = select
    r = req("GET", f"{_name(register)}/Balance({','.join(args)})", params)
    return {"count": len(r.get("value", [])), "value": r.get("value", r)}


if os.environ.get("ONEC_ALLOW_WRITE") == "1":
    @mcp.tool()
    def onec_create(entity: str, data: dict):
        """Создать объект: справочник, документ (непроведённым) или запись. data — поля как в onec_fields;
        ссылки передаются как <Поле>_Key с GUID."""
        return req("POST", _name(entity), json=data)

    @mcp.tool()
    def onec_update(entity: str, guid: str, data: dict):
        """Изменить поля объекта по Ref_Key (PATCH, меняются только переданные поля)."""
        return req("PATCH", _key(entity, guid), json=data)

    @mcp.tool()
    def onec_post_document(document: str, guid: str, unpost: bool = False):
        """Провести документ (или отменить проведение при unpost=true). document — Document_…"""
        if not document.startswith("Document_"):
            raise ToolError("Проводить можно только Document_…")
        return req("POST", _key(document, guid) + ("/Unpost()" if unpost else "/Post()"))


def main():
    mcp.run()


if __name__ == "__main__":
    main()
