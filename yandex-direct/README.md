# yandex-direct-mcp — MCP-сервер для Яндекс.Директ

Подключает Яндекс.Директ к Claude, Cursor и другим клиентам [MCP](https://modelcontextprotocol.io): ИИ-ассистент сам читает данные кабинета и отвечает на вопросы.

## Инструменты
| Инструмент | Что делает |
|---|---|
| `direct_campaigns` | Кампании аккаунта: id, название, тип, состояние, статус, дневной бюджет, показы/клики за всё время |
| `direct_ad_groups` | Группы объявлений по кампаниям: id, название, регионы, статус, тип |
| `direct_ads` | Объявления: тексты, заголовки, ссылки, статус модерации и показов |
| `direct_keywords` | Ключевые фразы и автотаргетинг: фраза, состояние, статус, ставки, статистика показов |
| `direct_report` | Отчёт статистики. Даты YYYY-MM-DD (по умолчанию 7 дней). Деньги в рублях, без НДС |
| `direct_dictionaries` | Справочники Директа: GeoRegions, Currencies, Interests, Constants, AdCategories и др |
| `direct_campaigns_set_state` | Остановить или запустить кампании. action: suspend или resume |
| `direct_keywords_set_state` | Остановить или запустить ключевые фразы. action: suspend или resume |

### Запись (выключена по умолчанию)
`YANDEX_DIRECT_ALLOW_WRITE=1` включает: `direct_campaigns_set_state`, `direct_keywords_set_state` — остановить/запустить кампании и фразы. Бюджеты, ставки и стратегии сервер не трогает.

## Где взять доступ
1. Зарегистрируйте приложение на https://oauth.yandex.ru с доступом «Использование API Яндекс.Директа».
2. Подайте заявку на доступ к API в интерфейсе Директа: Инструменты → API.
3. Получите OAuth-токен: `https://oauth.yandex.ru/authorize?response_type=token&client_id=<ID приложения>`.
4. Агентствам и представителям: укажите логин клиента в `YANDEX_DIRECT_CLIENT_LOGIN`.

## Подключение
Нужен [uv](https://docs.astral.sh/uv/). Устанавливать пакет отдельно не нужно.

**Claude Code:**
```bash
claude mcp add yandex-direct -e YANDEX_DIRECT_TOKEN=... -e YANDEX_DIRECT_CLIENT_LOGIN=... -- \
  uvx --from "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=yandex-direct" yandex-direct-mcp
```

**Claude Desktop / Cursor** (`claude_desktop_config.json`, `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "yandex-direct": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=yandex-direct", "yandex-direct-mcp"],
      "env": {
        "YANDEX_DIRECT_TOKEN": "OAuth-токен",
        "YANDEX_DIRECT_CLIENT_LOGIN": "логин клиента (необязательно)"
      }
    }
  }
}
```

## Примеры вопросов
- «Сравни кампании за прошлую неделю: расход, клики, конверсии, цена конверсии.»
- «Какие площадки РСЯ съели бюджет без конверсий за 14 дней?»
- «Покажи поисковые запросы, по которым были клики, но не было целей.»

Лицензия MIT. Часть набора [ru-mcp](https://github.com/RoXyGeNOFF/ru-mcp).
