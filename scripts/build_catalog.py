"""Собирает компактные каталоги методов из официальных спецификаций OpenAPI.

    python scripts/build_catalog.py            # specs/*.json → src/ru_mcp/catalogs/*.json

Спецификации (specs/, в git не хранятся) скачиваются браузером с официальных порталов:
  WB          — dev.wildberries.ru/docs/openapi/<раздел> (спецификация встроена в страницу, __redoc_state)
  Ozon        — docs.ozon.ru/api/seller/swagger.json
  Ozon Perf   — docs.ozon.ru/api/performance/swagger.json
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ru_mcp.core.safety import body_has_money, classify  # noqa: E402


def raise_for_body(level, body):
    """Запись, у которой в теле есть цена/скидка/ставка/бюджет, — это деньги."""
    return "money" if level in ("write", "destructive") and body is not None and body_has_money(body) else level

VERBS = ("get", "post", "put", "patch", "delete")


def clean(text: str, limit: int) -> str:
    text = re.sub(r"\{\{.*?\}\}", "", text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # markdown-ссылки → текст
    text = re.sub(r"[*_`#>|]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


class Resolver:
    def __init__(self, spec):
        self.spec = spec

    def ref(self, node):
        seen = 0
        while isinstance(node, dict) and "$ref" in node and seen < 20:
            cur = self.spec
            for part in node["$ref"].lstrip("#/").split("/"):
                cur = cur.get(part.replace("~1", "/").replace("~0", "~"), {})
            node, seen = cur, seen + 1
        return node

    def schema(self, node, depth=0):
        """Сжатая схема: тип, обязательные поля, описания до 100 символов, вложенность до 4 уровней."""
        node = self.ref(node)
        if not isinstance(node, dict):
            return None
        for key in ("allOf", "oneOf", "anyOf"):
            if key in node:
                parts = [self.schema(x, depth) for x in node[key]]
                parts = [p for p in parts if p]
                if key == "allOf":
                    merged = {"type": "object", "properties": {}, "required": []}
                    for p in parts:
                        merged["properties"].update(p.get("properties", {}))
                        merged["required"] += p.get("required", [])
                    return {k: v for k, v in merged.items() if v}
                return {key: parts[:4]}
        out = {}
        t = node.get("type") or ("object" if "properties" in node else None)
        if t:
            out["type"] = t
        if node.get("description"):
            out["d"] = clean(node["description"], 100)
        for k in ("enum", "format", "default", "example", "maximum", "minimum", "maxItems"):
            if node.get(k) is not None and k != "example":
                out[k] = node[k][:15] if k == "enum" else node[k]
        if depth >= 4:
            return out
        if t == "array" and "items" in node:
            out["items"] = self.schema(node["items"], depth + 1)
        if "properties" in node:
            out["properties"] = {n: self.schema(p, depth + 1) for n, p in list(node["properties"].items())[:60]}
            if node.get("required"):
                out["required"] = node["required"]
        return out


def build_ops(spec, service, section_of=None, host=None, sec_name=None):
    r = Resolver(spec)
    ops = []
    for path, item in spec.get("paths", {}).items():
        for verb in VERBS:
            op = item.get(verb)
            if not op:
                continue
            servers = item.get("servers") or op.get("servers") or spec.get("servers") or [{}]
            h = host or servers[0].get("url", "")
            if h.startswith("//"):
                h = "https:" + h
            h = re.sub(r":443$", "", h)
            params = []
            for p in (item.get("parameters", []) + op.get("parameters", [])):
                p = r.ref(p)
                if p.get("in") not in ("path", "query"):
                    continue
                sch = r.ref(p.get("schema", {}))
                params.append({k: v for k, v in {
                    "name": p["name"], "in": p["in"], "required": p.get("required", False),
                    "type": sch.get("type"), "d": clean(p.get("description", ""), 120),
                    "enum": sch.get("enum")}.items() if v not in (None, "", [])})
            body = None
            rb = r.ref(op.get("requestBody", {}))
            content = rb.get("content", {}) if isinstance(rb, dict) else {}
            if "application/json" in content:
                body = r.schema(content["application/json"].get("schema", {}))
            readonly = op.get("x-readonly-method")
            tags = op.get("tags") or [section_of or ""]
            oid = op.get("operationId") or f"{verb}_{path}"
            oid = re.sub(r"[^A-Za-z0-9]+", "_", oid).strip("_")
            ops.append({k: v for k, v in {
                "id": oid,
                "method": verb.upper(),
                "host": h,
                "path": path,
                "section": sec_name or (tags[0] if tags else ""),
                "summary": clean(op.get("summary", ""), 160),
                "description": clean(op.get("description", ""), 600),
                "level": raise_for_body(classify(verb, path, readonly if isinstance(readonly, bool) else None,
                                                 clean(op.get("summary", ""), 200),
                                                 ads=service == "ozon_perf" or "advert" in h), body),
                "deprecated": bool(op.get("deprecated")) or None,
                "params": params or None,
                "body": body,
            }.items() if v is not None})
    return ops


def unique(ops):
    seen, out = set(), []
    for o in ops:
        key = o["id"]
        if key in seen:
            o["id"] = f"{key}_{o['method'].lower()}"
        seen.add(o["id"])
        out.append(o)
    return out


def write(name, ops):
    dst = ROOT / "src/ru_mcp/catalogs" / f"{name}.json"
    dst.write_text(json.dumps({"service": name, "count": len(ops), "operations": ops},
                              ensure_ascii=False, separators=(",", ":")))
    levels = {}
    for o in ops:
        levels[o["level"]] = levels.get(o["level"], 0) + 1
    print(f"{name}: {len(ops)} методов {levels} → {dst.relative_to(ROOT)} ({dst.stat().st_size // 1024} КБ)")


STRICT = ["read", "write", "destructive", "money"]


def build_avito(spec):
    """Авито не публикует спецификации в открытом доступе (антибот). Основа — курированный каталог
    из github.com/ilyautov/marketplaces-mcp-ru (MIT, © 2026 Ilya Utov), собранный по официальной
    документации developers.avito.ru. Уровень риска пересчитываем своими правилами и берём строжайший."""
    host = "https://" + spec["default_host"]
    ops = []
    for e in spec["endpoints"]:
        params = e.get("params") or {}
        q = [{"name": n.strip(), "in": "query"} for n in (params.get("query") or "").split(",") if n.strip()]
        q += [{"name": n, "in": "path", "required": True} for n in re.findall(r"\{(\w+)\}", e["path"])]
        body = None
        if params.get("body"):
            body = {"type": "object", "properties": {n.strip(): {} for n in params["body"].split(",") if n.strip()}}
        mine = raise_for_body(classify(e["method"], e["path"], None, e["summary"]), body)
        level = max(mine, e["safety"], key=STRICT.index)
        if (e["method"], e["path"]) in AVITO_READ:
            level = "read"
        ops.append({k: v for k, v in {
            "id": e["operation_id"].removeprefix("avito_"), "method": e["method"], "host": host,
            "path": e["path"], "section": e["section"], "summary": e["summary"], "level": level,
            "deprecated": True if "устарел" in e["summary"].lower() else None,
            "params": q or None, "body": body, "doc": e.get("doc")}.items() if v is not None})
    return ops


AVITO_READ = {("POST", "/core/v1/accounts/{user_id}/vas/prices"), ("POST", "/promotion/v1/items/services/dict")}


def main():
    specs = ROOT / "specs"
    wb = json.loads((specs / "wb.json").read_text())
    ops = []
    for sec, spec in wb.items():
        title = spec.get("info", {}).get("title", sec)
        for o in build_ops(spec, "wb", sec_name=title):
            o["section"] = f"{title} · {o['section']}" if o["section"] and o["section"] != title else title
            ops.append(o)
    write("wb", unique(ops))
    write("ozon", unique(build_ops(json.loads((specs / "ozon.json").read_text()), "ozon")))
    write("ozon_perf", unique(build_ops(json.loads((specs / "ozon-perf.json").read_text()), "ozon_perf")))
    write("avito", unique(build_avito(json.loads((specs / "avito.json").read_text()))))


if __name__ == "__main__":
    main()
