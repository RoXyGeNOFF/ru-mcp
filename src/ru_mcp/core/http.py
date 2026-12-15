"""HTTP-клиент: повторы при 429/5xx только для чтения, понятные ошибки без утечки ключей."""
import os
import re
import time

import httpx
from mcp.server.mcpserver.exceptions import ToolError

TIMEOUT = float(os.environ.get("RU_MCP_TIMEOUT", "60"))
UA = "ru-mcp (+https://github.com/RoXyGeNOFF/ru-mcp)"
SECRET_IN_TEXT = re.compile(r"(Bearer\s+|api[-_]?key[\"':=\s]+|token[\"':=\s]+)[A-Za-z0-9._\-]{8,}", re.I)


def account_env(name: str, account: str | None = None) -> str | None:
    """Переменная с учётом кабинета: WB_TOKEN или WB_TOKEN__SHOP2 для account='shop2'."""
    if account:
        return os.environ.get(f"{name}__{account.upper()}")
    return os.environ.get(name)


def accounts(name: str) -> list[str]:
    """Список настроенных кабинетов по основной переменной (default + суффиксы __NAME)."""
    out = ["default"] if os.environ.get(name) else []
    prefix = name + "__"
    out += sorted(k[len(prefix):].lower() for k in os.environ if k.startswith(prefix) and os.environ[k])
    return out


def _retry_after(r: httpx.Response, attempt: int) -> float:
    for h in ("Retry-After", "X-Ratelimit-Retry", "X-RateLimit-Reset"):
        v = r.headers.get(h)
        if v:
            try:
                return min(float(v), 65.0)
            except ValueError:
                pass
    return min(2 ** attempt * 2, 30)


def request(client: httpx.Client, method: str, url: str, *, idempotent: bool, label: str, **kw) -> httpx.Response:
    """Запрос с повторами. Запись повторяется только при 429 (запрос точно не выполнен),
    при 5xx — нет: исход неизвестен, дубль заказа или ответа хуже ошибки."""
    last = None
    for attempt in range(4):
        try:
            r = client.request(method, url, **kw)
        except httpx.TransportError as e:
            last = e
            if not idempotent or attempt == 3:
                raise ToolError(f"{label}: сеть недоступна ({type(e).__name__}). Повторите позже.") from None
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429 or (r.status_code >= 500 and idempotent):
            if attempt < 3:
                time.sleep(_retry_after(r, attempt))
                continue
        return r
    raise ToolError(f"{label}: {last}")


def raise_for(r: httpx.Response, label: str) -> None:
    if r.status_code < 400:
        return
    text = SECRET_IN_TEXT.sub(r"\1[скрыто]", r.text[:800])
    hint = {401: "ключ неверный или истёк", 403: "у ключа нет доступа к этому разделу (проверьте права токена)",
            404: "метод или объект не найден", 429: "превышен лимит запросов — подождите минуту"}.get(r.status_code, "")
    raise ToolError(f"{label}: HTTP {r.status_code}{' — ' + hint if hint else ''}. Ответ API: {text}")


def json_or_text(r: httpx.Response):
    if not r.content:
        return {"ok": True, "status": r.status_code}
    ctype = r.headers.get("content-type", "")
    if "json" in ctype or r.content[:1] in (b"{", b"["):
        try:
            return r.json()
        except ValueError:
            pass
    if ctype.startswith(("application/pdf", "image/", "application/zip", "application/octet")):
        return {"binary": True, "content_type": ctype, "bytes": len(r.content),
                "_note": "Файл не передаётся в модель. Скачайте его в кабинете или своим скриптом."}
    return {"text": r.text[:20000]}
