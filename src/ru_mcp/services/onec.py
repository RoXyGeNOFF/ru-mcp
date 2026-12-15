"""1С:Предприятие через стандартный интерфейс OData — любая конфигурация (БП, УТ, КА, ERP, УНФ, ЗУП).

ONEC_ODATA_URL — http://server/base/odata/standard.odata; ONEC_USER, ONEC_PASSWORD.
Несколько баз: ONEC_ODATA_URL__<ИМЯ>, ONEC_USER__<ИМЯ>, ONEC_PASSWORD__<ИМЯ> (base="<имя>").
ONEC_ALLOW_WRITE=1 — создание, изменение, проведение. ONEC_VERIFY_TLS=0 — самоподписанный сертификат.

Публикация: конфигуратор → Администрирование → Публикация на веб-сервере, состав объектов —
обработкой «Настройка автоматического REST-сервиса» (или УстановитьСоставСтандартногоИнтерфейсаOData).
"""
import os
import re
from urllib.parse import quote

import defusedxml.ElementTree as ET
import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import http, safety, tools

GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
NAME = re.compile(r"[^\W\d]\w*")
PERIOD = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?")
TABLES = {"Balance", "Turnovers", "BalanceAndTurnovers", "SliceLast", "SliceFirst", "DrCrTurnovers"}
_clients: dict[str, httpx.Client] = {}
_meta: dict[str, tuple[dict, list, dict]] = {}


def _client(base):
    key = base or ""
    if key not in _clients:
        url = http.account_env("ONEC_ODATA_URL", base)
        if not url:
            raise ToolError(f"Не задан ONEC_ODATA_URL{'__' + base.upper() if base else ''} "
                            f"(http://сервер/база/odata/standard.odata).")
        _clients[key] = httpx.Client(
            base_url=url.rstrip("/") + "/", timeout=120, headers={"User-Agent": http.UA},
            auth=(http.account_env("ONEC_USER", base) or "", http.account_env("ONEC_PASSWORD", base) or ""),
            verify=os.environ.get("ONEC_VERIFY_TLS", "1") != "0")
    return _clients[key]


def req(method, path, params=None, base=None, idempotent=True, **kw):
    """path собран только из проверенных и закодированных частей."""
    p = {"$format": "json"} | (params or {})
    r = http.request(_client(base), method, path, idempotent=idempotent, label=f"1С {method} {path[:80]}",
                     params=p, **kw)
    http.raise_for(r, f"1С {path[:80]}")
    return http.json_or_text(r)


def _metadata(base):
    key = base or ""
    if key not in _meta:
        r = http.request(_client(base), "GET", "$metadata", idempotent=True, label="1С $metadata")
        http.raise_for(r, "1С $metadata")
        root = ET.fromstring(r.content)
        types, sets, enums = {}, [], {}
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag == "EntityType":
                types[el.get("Name")] = [(p.get("Name"), p.get("Type")) for p in el
                                         if p.tag.split("}")[-1] in ("Property", "NavigationProperty")]
            elif tag == "EntitySet":
                sets.append(el.get("Name"))
            elif tag == "EnumType":
                enums[el.get("Name")] = [m.get("Name") for m in el if m.tag.split("}")[-1] == "Member"]
        _meta[key] = (types, sets, enums)
    return _meta[key]


def _name(name, base):
    """Имя объекта идёт в путь URL: только буквы/цифры/_ и только опубликованные наборы."""
    if not NAME.fullmatch(name or ""):
        raise ToolError(f"Некорректное имя объекта: {name!r}")
    if name not in _metadata(base)[1]:
        raise ToolError(f"{name} не опубликован в OData. Список — onec_entities.")
    return quote(name, safe="")


def _guid(g):
    if not GUID.fullmatch(g or ""):
        raise ToolError("Нужен Ref_Key вида 00000000-0000-0000-0000-000000000000")
    return g


def _date(v, end=False):
    if not PERIOD.fullmatch(v):
        raise ToolError("Дата: YYYY-MM-DD или YYYY-MM-DDTHH:MM:SS")
    return f"datetime'{v if 'T' in v else v + ('T23:59:59' if end else 'T00:00:00')}'"


def _cond(name, value):
    if re.search(r"[/\\?#]", value):
        raise ToolError(f"В {name} недопустимы символы / \\ ? #")
    return f"{name}='" + quote(value.replace("'", "''"), safe="'=_-:.,() ").replace(" ", "%20") + "'"


def _odata_params(filter="", select="", orderby="", expand="", top=50, skip=0):
    p = {"$top": max(1, min(top, 1000)), "$skip": skip}
    for k, v in (("$filter", filter), ("$select", select), ("$orderby", orderby), ("$expand", expand)):
        if v:
            p[k] = v
    return p


def _write(confirm):
    try:
        safety.check("onec", "write", confirm)
    except safety.Blocked as e:
        raise ToolError(str(e)) from None


def setup(mcp):
    @mcp.tool()
    def onec_check(base: str | None = None):
        """Проверка подключения к базе 1С: опубликованные объекты по видам, режим записи."""
        _meta.pop(base or "", None)
        _, sets, enums = _metadata(base)
        kinds = {}
        for s in sets:
            kind = s.split("_", 1)[0]
            kinds[kind] = kinds.get(kind, 0) + 1
        bases = http.accounts("ONEC_ODATA_URL")
        return {"published": kinds, "enums": len(enums), "bases": bases,
                "write_enabled": safety.allowed("onec", "write")}

    @mcp.tool()
    def onec_entities(search: str = "", prefix: str = "", base: str | None = None):
        """Опубликованные объекты. prefix: Catalog_, Document_, InformationRegister_, AccumulationRegister_,
        AccountingRegister_, ChartOfAccounts_, ChartOfCharacteristicTypes_, Enum_. search — часть имени."""
        _, sets, _ = _metadata(base)
        found = [s for s in sets if s.startswith(prefix) and search.lower() in s.lower()]
        return {"total": len(found), "entities": found[:500]}

    @mcp.tool()
    def onec_fields(entity: str, base: str | None = None):
        """Поля объекта (имя и тип) или значения перечисления (Enum_…)."""
        types, _, enums = _metadata(base)
        if entity in enums:
            return {"enum": entity, "values": enums[entity]}
        if entity not in types:
            close = [t for t in list(types) + list(enums) if entity.lower() in t.lower()][:20]
            raise ToolError(f"Нет типа {entity}. Похожие: {close}")
        return {"entity": entity, "fields": types[entity]}

    @mcp.tool()
    def onec_query(entity: str, filter: str = "", select: str = "", orderby: str = "", expand: str = "",
                   top: int = 50, skip: int = 0, base: str | None = None):
        """Выборка (OData). entity — например Catalog_Контрагенты, Document_РеализацияТоваровУслуг.
        filter: "Description eq 'ООО Ромашка'", "substringof('Ромаш', Description)",
        "Date ge datetime'2026-01-01T00:00:00' and Posted eq true", "DeletionMark eq false".
        select — поля через запятую (экономит ответ); expand — раскрыть ссылки (Контрагент)."""
        r = req("GET", _name(entity, base), _odata_params(filter, select, orderby, expand, top, skip), base)
        return tools.finish({"count": len(r.get("value", [])), "value": r.get("value", r)}, top)

    @mcp.tool()
    def onec_count(entity: str, filter: str = "", base: str | None = None):
        """Количество записей (с фильтром) — без выгрузки самих записей."""
        r = http.request(_client(base), "GET", _name(entity, base) + "/$count", idempotent=True, label="1С $count",
                         params={"$filter": filter} if filter else None)
        http.raise_for(r, "1С $count")
        return {"entity": entity, "count": int(r.text.strip() or 0)}

    @mcp.tool()
    def onec_get(entity: str, guid: str, expand: str = "", base: str | None = None):
        """Один объект по Ref_Key (GUID), с табличными частями."""
        return tools.finish(req("GET", f"{_name(entity, base)}(guid'{_guid(guid)}')",
                                {"$expand": expand} if expand else None, base), 200)

    @mcp.tool()
    def onec_register(register: str, table: str = "Balance", period: str = "", start: str = "", end: str = "",
                      condition: str = "", account_condition: str = "", select: str = "", top: int = 200,
                      base: str | None = None):
        """Виртуальные таблицы регистров — главное для учёта:
        Balance — остатки на дату (period); Turnovers — обороты за start..end; BalanceAndTurnovers — остатки
        и обороты; SliceLast/SliceFirst — срез последних/первых регистра сведений (цены, курсы) на period;
        DrCrTurnovers — обороты Дт/Кт регистра бухгалтерии.
        register: AccumulationRegister_ТоварыНаСкладах, InformationRegister_ЦеныНоменклатуры,
        AccountingRegister_Хозрасчетный. condition — фильтр по измерениям: "Склад_Key eq guid'…'".
        account_condition — для бухгалтерии: "Account_Key eq guid'…'" (счёт из ChartOfAccounts_Хозрасчетный)."""
        if table not in TABLES:
            raise ToolError(f"table: {', '.join(sorted(TABLES))}")
        args = []
        if table in ("Balance", "SliceLast", "SliceFirst") and period:
            args.append("Period=" + _date(period, end=True))
        if table in ("Turnovers", "BalanceAndTurnovers", "DrCrTurnovers"):
            if start:
                args.append("StartPeriod=" + _date(start))
            if end:
                args.append("EndPeriod=" + _date(end, end=True))
        if account_condition:
            args.append(_cond("AccountCondition", account_condition))
        if condition:
            args.append(_cond("Condition", condition))
        params = {"$top": max(1, min(top, 5000))} | ({"$select": select} if select else {})
        r = req("GET", f"{_name(register, base)}/{table}({','.join(args)})", params, base)
        return tools.finish({"count": len(r.get("value", [])), "value": r.get("value", r)}, top)

    @mcp.tool()
    def onec_movements(document: str, guid: str, register: str, top: int = 200, base: str | None = None):
        """Движения документа по регистру: что именно документ записал в учёт.
        document — Document_…, register — AccumulationRegister_… / AccountingRegister_… / InformationRegister_…"""
        if not document.startswith("Document_"):
            raise ToolError("document — Document_…")
        _name(document, base)
        flt = f"Recorder eq cast(guid'{_guid(guid)}', '{document}')"
        r = req("GET", _name(register, base), {"$filter": flt, "$top": max(1, min(top, 5000))}, base)
        return tools.finish({"count": len(r.get("value", [])), "value": r.get("value", r)}, top)

    @mcp.tool()
    def onec_create(entity: str, data: dict, confirm: bool = False, base: str | None = None):
        """Создать объект (документ — непроведённым). Поля — как в onec_fields, ссылки — <Поле>_Key с GUID.
        Нужен ONEC_ALLOW_WRITE=1 и confirm=true после согласия пользователя."""
        _write(confirm)
        return req("POST", _name(entity, base), base=base, idempotent=False, json=data)

    @mcp.tool()
    def onec_update(entity: str, guid: str, data: dict, confirm: bool = False, base: str | None = None):
        """Изменить переданные поля объекта по Ref_Key (PATCH). Нужен ONEC_ALLOW_WRITE=1 и confirm=true."""
        _write(confirm)
        return req("PATCH", f"{_name(entity, base)}(guid'{_guid(guid)}')", base=base, idempotent=False, json=data)

    @mcp.tool()
    def onec_post_document(document: str, guid: str, unpost: bool = False, confirm: bool = False,
                           base: str | None = None):
        """Провести документ или отменить проведение (unpost=true). Нужен ONEC_ALLOW_WRITE=1 и confirm=true."""
        _write(confirm)
        if not document.startswith("Document_"):
            raise ToolError("Проводить можно только Document_…")
        return req("POST", f"{_name(document, base)}(guid'{_guid(guid)}')/{'Unpost' if unpost else 'Post'}()",
                   base=base, idempotent=False)
