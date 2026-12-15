"""Уровни риска методов и проверка разрешений.

read        — только чтение, выполняется сразу;
write       — меняет данные (карточки, ответы, статусы), нужен {SVC}_ALLOW_WRITE=1;
destructive — удаляет/отменяет/архивирует, нужен {SVC}_ALLOW_WRITE=1 и явное подтверждение;
money       — тратит или меняет деньги (цены, скидки, ставки, бюджеты, продвижение),
              нужен отдельный {SVC}_ALLOW_MONEY=1.

Разрешения задаются только переменными окружения, которые ставит человек при подключении сервера:
модель не может разрешить себе запись или траты аргументом инструмента.
"""
import os
import re

LEVELS = ("read", "write", "destructive", "money")

MONEY = re.compile(
    r"price|discount|bids?\b|bid[-_]|budget|deposit|payment|/pay\b|pricing|strateg|cpm|cpc|/vas\b|vas[-_]|"
    r"promo|/actions/|auction|cashback|/adv/v\d/(start|pause|stop)|campaign/\{\w+\}/(activate|start)", re.I)
REPORT = re.compile(r"/(reports?|statistics?|analytics)(/|$)|-report(/|$)|_report(/|$)", re.I)
READ_WORDS = {
    "list", "info", "get", "search", "stat", "stats", "statistic", "statistics", "report", "reports", "analytics",
    "history", "tree", "attribute", "attributes", "values", "count", "check", "limits", "limit", "rating", "ratings",
    "summary", "calculate", "find", "filter", "export", "status", "timeslot", "timeslots", "products", "data",
    "balance", "chats", "chat", "messages", "query", "queries", "pages", "details", "detail", "roles", "generate",
    "download", "documents", "funnel", "texts", "groups", "offices", "client", "by-quantity", "discounted",
    "candidates", "recommendation", "recommendations", "totals", "min", "minimum"}
WRITE_WORDS = {
    "create", "update", "set", "import", "add", "edit", "upload", "send", "confirm", "ship", "move", "change",
    "activate", "start", "stop", "pause", "resume", "unarchive", "answer", "apply", "pack", "assign", "save",
    "approve", "split", "accept", "link", "enable", "disable", "invite", "mark", "post", "copy", "rename"}
DESTRUCTIVE_WORDS = {
    "delete", "remove", "archive", "cancel", "deactivate", "unlink", "clear", "reject", "reset", "revoke",
    "terminate", "block", "drop"}


SUM_DESTRUCTIVE = re.compile(r"^(удал|отмен|архив|отклон|сброс|отвяз|аннулир|delete|remove|cancel|archive|reject|reset|unlink|revoke)", re.I)
SUM_WRITE = re.compile(
    r"^(добав|созда|обнов|измен|установ|задат|перевест|перевес|включ|отключ|выключ|настро|загруз|отправ|подтверд|"
    r"собрат|привяз|связ|свяж|ответить|редакт|перенест|перенес|уточн|указат|открыт|сгенер|провалид|запуст|"
    r"останов|приостан|возобнов|передат|примен|закреп|откреп|прочит|пометит|set|add|create|update|edit|upload|"
    r"send|confirm|change|enable|disable|start|stop|pause|resume|move|assign|attach|bind|pin|unpin|apply|save|"
    r"mark|rename|copy|replace|launch|renew|ship|pack|split)", re.I)
SUM_READ = re.compile(
    r"^(получ|спис|информац|отч[её]т|статус|провер|поиск|найти|узнать|статист|количеств|рейтинг|"
    r"get|list|retriev|search|check|find|count|statistic|report)", re.I)
SUM_MONEY = re.compile(
    r"(?<![а-яё])(цен[аыуеоё]|цены|ставк)|скидк|бюджет|пополн|акци[июяей]|промокод|рассрочк|кешб|кэшб|продвижен|"
    r"\bprices?\b|discount|\bbids?\b|budget|deposit|promotion|cashback|daily limit", re.I)
# Точечные исправления, где ни путь, ни описание не говорят правду
OVERRIDES = {
    ("POST", "/api/advert/v2/budget"): "read",
    ("POST", "/api/advert/v1/bids/min"): "read",
    ("POST", "/v3/finance/transaction/totals"): "read",
    ("POST", "/v2/delivery/checkout"): "read",
    ("POST", "/api/client/min/sku"): "read",
    ("POST", "/external/api/dynamic_budget"): "read",
}


MONEY_FIELD = re.compile(r"^(price|old_?price|min_?price|marketing_?price|premium_?price|prices|discount\w*|"
                         r"club_?discount|bid|bids|\w*_bid|cpm|cpc|budget\w*|daily_?budget|strategy\w*|"
                         r"average_?cp[cma]|context_?bid|bidding_?strategy|vat|currency_?code_?price)$", re.I)


def body_has_money(schema, depth: int = 0) -> bool:
    """Есть ли в схеме тела (или в самом теле запроса) поля цены, скидки, ставки, бюджета, стратегии.
    Нужна потому, что «создать или обновить товар» в Ozon/WB заодно ставит цену."""
    if depth > 8:
        return False
    if isinstance(schema, dict):
        for k, v in schema.items():
            name = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", str(k))
            if MONEY_FIELD.match(name) and k not in ("properties", "items", "type", "d", "required"):
                return True
            if body_has_money(v, depth + 1):
                return True
    elif isinstance(schema, list):
        return any(body_has_money(x, depth + 1) for x in schema)
    return False


def _tokens(segment: str) -> set[str]:
    return set(re.split(r"[-_.]", segment)) | {segment}


def classify(method: str, path: str, readonly_flag: bool | None = None, summary: str = "",
             ads: bool = False) -> str:
    """Уровень риска метода. Сигналы: HTTP-метод, флаг x-readonly-method, слова пути, глагол описания.
    Строгость: money > destructive > write > read; неясное — write. ads=True: в рекламных API любая
    запись (кроме удаления и остановки) считается тратами."""
    m = method.upper()
    if (m, path) in OVERRIDES:
        return OVERRIDES[(m, path)]
    s = (summary or "").strip()
    segs = [x for x in path.lower().strip("/").split("/") if x and not x.startswith("{")]
    last = _tokens(segs[-1]) if segs else set()
    if readonly_flag is True:
        return "read"
    if m in ("GET", "HEAD"):
        # Обычно GET — чтение, но WB и Ozon Performance запускают, останавливают и удаляют кампании
        # GET-запросом (/adv/v0/start, /adv/v0/delete, .../all_sku_promo/set_bid). Решает описание.
        changes = bool(last & (WRITE_WORDS | DESTRUCTIVE_WORDS) or "set_bid" in last
                       or SUM_WRITE.match(s) or SUM_DESTRUCTIVE.match(s))
        if not changes or SUM_READ.match(s) or re.match(r"^(get|list)\b", s, re.I):
            return "read"
    tail = set().union(*(_tokens(x) for x in segs[-2:])) if segs else set()
    destructive = m == "DELETE" or bool(last & DESTRUCTIVE_WORDS) or bool(SUM_DESTRUCTIVE.match(s))
    mutating = (destructive or m in ("PUT", "PATCH") or bool(last & WRITE_WORDS) or bool(SUM_WRITE.match(s)))
    readish = bool(SUM_READ.match(s)) or bool(tail & READ_WORDS)
    if REPORT.search(path) and not destructive and not SUM_WRITE.match(s):
        return "read"                      # создание и получение отчётов данные не меняет
    money_path = bool(MONEY.search(path))
    if mutating and (money_path or SUM_MONEY.search(s)):
        return "destructive" if destructive and not money_path and not SUM_MONEY.search(s) else "money"
    if money_path and not readish:
        return "money"
    if destructive:
        return "destructive"
    if mutating:
        return "money" if ads else "write"
    if m == "POST" and readonly_flag is None and readish:
        return "read"
    return "money" if ads else "write"


class Blocked(Exception):
    pass


def _on(name: str) -> bool:
    """1/true/yes — включено (Claude Desktop передаёт флажки из окна установки как true/false)."""
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def allowed(service: str, level: str) -> bool:
    env = service.upper().replace("-", "_")
    if level == "read":
        return True
    write = _on(f"{env}_ALLOW_WRITE")
    if level == "money":
        return write and _on(f"{env}_ALLOW_MONEY")
    return write


def check(service: str, level: str, confirm: bool) -> None:
    """Пропускает вызов или объясняет, что нужно для разрешения."""
    env = service.upper().replace("-", "_")
    if level == "read":
        return
    # Деньги — надстройка над записью: нужны оба флага, иначе удаление с ценой в теле
    # (переквалифицированное в money) прошло бы без разрешения на запись
    if not _on(f"{env}_ALLOW_WRITE"):
        raise Blocked(f"Метод меняет данные ({level}). Сервер запущен только на чтение: для записи человек должен "
                      f"запустить его с {env}_ALLOW_WRITE=1" + (f" и {env}_ALLOW_MONEY=1." if level == "money" else "."))
    if level == "money":
        if not _on(f"{env}_ALLOW_MONEY"):
            raise Blocked(f"Метод тратит или меняет деньги (цены, ставки, бюджеты). Он выключен: человек должен "
                          f"запустить сервер с {env}_ALLOW_MONEY=1. Предложите пользователю сделать это вручную в кабинете.")
    if not confirm:
        raise Blocked(f"Метод уровня «{level}». Покажите пользователю, что именно изменится, получите его согласие "
                      f"и повторите вызов с confirm=true.")
