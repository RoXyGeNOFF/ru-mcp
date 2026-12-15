"""Маскирование персональных данных и секретов в ответах API до того, как они попадут в модель.

Включено по умолчанию: телефоны, email, ФИО и адреса покупателей, паспорта, токены.
Отключение — RU_MCP_PRIVACY=off (например, для своей учётной системы, где ФИО нужны).
Маска стабильная: одно и то же значение всегда даёт одну и ту же метку (#a1b2), поэтому модель
может сопоставлять «тот же покупатель» в разных ответах, не видя самих данных.
"""
import hashlib
import os
import re

SECRET_KEYS = re.compile(r"(^|_)(token|secret|password|passwd|api_?key|apikey|authorization|access_?token|"
                         r"refresh_?token|client_?secret|cookie|session)($|_)", re.I)
PHONE_KEYS = re.compile(r"phone|tel(ephone)?$|mobile|msisdn|телефон", re.I)
EMAIL_KEYS = re.compile(r"e?mail|почт", re.I)
NAME_KEYS = re.compile(r"(^|_)(fio|full_?name|first_?name|last_?name|middle_?name|surname|patronymic|"
                       r"buyer_?name|customer_?name|client_?name|user_?name|recipient_?name|contact_?name|"
                       r"addressee|receiver_?name)$|^(фио|фамилия|имя|отчество|полноеимя|фиополностью)$", re.I)
ADDRESS_KEYS = re.compile(r"(^|_)(address|addr|address_?tail|full_?address|street|house|flat|apartment|"
                          r"apt|entrance|floor|intercom|zip_?code|postcode|coordinates?|lat|lon|latitude|longitude)$|"
                          r"^адрес", re.I)
DOC_KEYS = re.compile(r"passport|snils|birth_?date|birthday|date_?of_?birth|паспорт|снилс|датарождения|"
                      r"серия|номердокумента", re.I)
PERSON_CONTAINERS = re.compile(r"^(user|users|buyer|customer|client|recipient|addressee|author|interlocutor|"
                               r"sender|contact|courier|receiver|driver|person|owner|participants?|"
                               r"user_?info|buyer_?info|customer_?info)$", re.I)

PHONE_RE = re.compile(r"(?<!\d)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CARD_RE = re.compile(r"(?<![\w-])\d{4}([ -]?)\d{4}\1\d{4}\1\d{4}(?![\w-])")


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    total = sum((d * 2 - 9 if d * 2 > 9 else d * 2) if i % 2 == len(digits) % 2 else d
                for i, d in enumerate(digits))
    return total % 10 == 0 and len(set(digits)) > 1


def enabled() -> bool:
    return os.environ.get("RU_MCP_PRIVACY", "on").lower() not in ("off", "0", "false", "no")


def _tag(value: str) -> str:
    return hashlib.blake2s(value.encode(), digest_size=2, key=b"ru-mcp").hexdigest()


def mask_phone(v: str) -> str:
    digits = re.sub(r"\D", "", v)
    return f"+7···{digits[-2:]} #{_tag(digits[-10:])}" if len(digits) >= 10 else "[тел. скрыт]"


def mask_email(v: str) -> str:
    user, _, domain = v.partition("@")
    return f"{user[:1]}···@{domain} #{_tag(v.lower())}"


def mask_name(v: str) -> str:
    parts = [p for p in re.split(r"\s+", v.strip()) if p]
    return (" ".join(p[0] + "." for p in parts[:3]) + f" #{_tag(v.strip().lower())}") if parts else v


def mask_address(v: str) -> str:
    # Оставляем регион/город (первый фрагмент до запятой) — он нужен для аналитики по географии
    head = v.split(",")[0].strip()
    return f"{head}, [адрес скрыт] #{_tag(v)}" if "," in v else f"[адрес скрыт] #{_tag(v)}"


def scrub_text(s: str) -> str:
    s = PHONE_RE.sub(lambda m: mask_phone(m.group()), s)
    s = EMAIL_RE.sub(lambda m: mask_email(m.group()), s)
    return CARD_RE.sub(lambda m: "[номер карты скрыт]" if _luhn(m.group()) else m.group(), s)


def _mask_value(key: str, value, in_person: bool):
    if not isinstance(value, str) or not value:
        return value
    if SECRET_KEYS.search(key):
        return "[скрыто]"
    if PHONE_KEYS.search(key):
        return mask_phone(value)
    if EMAIL_KEYS.search(key) and "@" in value:
        return mask_email(value)
    if NAME_KEYS.search(key) or (in_person and key.lower() in ("name", "fullname", "title")):
        return mask_name(value)
    if DOC_KEYS.search(key):
        return "[скрыто]"
    if ADDRESS_KEYS.search(key):
        # Город оставляем только у полного адреса («Казань, ул…»); хвост адреса, улица, квартира — целиком
        full = re.fullmatch(r"(full_?)?address|addr|адрес\w*", key, re.I)
        return mask_address(value) if full else f"[адрес скрыт] #{_tag(value)}"
    return scrub_text(value)


def scrub(data, _in_person: bool = False, _key: str = ""):
    """Рекурсивно маскирует структуру ответа. Числа и булевы не трогает (кроме координат)."""
    if not enabled():
        return data
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            ks = str(k)
            person = _in_person or bool(PERSON_CONTAINERS.match(ks))
            if isinstance(v, (dict, list)):
                out[k] = scrub(v, person, ks)
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and ADDRESS_KEYS.search(ks) \
                    and ks.lower() in ("lat", "lon", "latitude", "longitude"):
                out[k] = round(v, 1)  # точность ~10 км: город виден, дом — нет
            else:
                out[k] = _mask_value(ks, v, _in_person)
        return out
    if isinstance(data, list):
        # Список строк под «говорящим» ключом (phones, emails) маскируем по ключу
        return [_mask_value(_key, x, _in_person) if isinstance(x, str) and _key else scrub(x, _in_person, _key)
                for x in data]
    if isinstance(data, str):
        return scrub_text(data)
    return data
