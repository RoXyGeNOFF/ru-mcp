# avito-mcp — MCP-сервер для Авито

Подключает Авито к Claude, Cursor и другим клиентам [MCP](https://modelcontextprotocol.io): ИИ-ассистент сам читает данные кабинета и отвечает на вопросы.

## Инструменты
| Инструмент | Что делает |
|---|---|
| `avito_account` | Профиль аккаунта Авито и баланс кошелька (real — деньги, bonus — бонусы) |
| `avito_items` | Список объявлений. status: active, old, removed, blocked, rejected (можно через запятую) |
| `avito_item` | Подробности объявления: статус, ссылка, услуги продвижения и сроки |
| `avito_item_stats` | Статистика объявлений: просмотры, контакты, избранное. До 200 объявлений за раз |
| `avito_spendings` | Расходы аккаунта по дням/неделям/месяцам: продвижение, размещение, комиссии, прочее |
| `avito_calls` | Звонки по объявлениям (целевые действия CPA) начиная с даты YYYY-MM-DD (по умолчанию 30 дней) |
| `avito_chats` | Чаты мессенджера Авито. unread_only — только непрочитанные; item_ids — по объявлениям |
| `avito_chat_messages` | Сообщения одного чата, новые сверху |
| `avito_send_message` | Отправить текстовое сообщение в чат Авито от имени аккаунта |
| `avito_mark_chat_read` | Отметить чат прочитанным |

### Запись (выключена по умолчанию)
`AVITO_ALLOW_WRITE=1` включает: `avito_send_message`, `avito_mark_chat_read` — ответы в мессенджере.

## Где взять доступ
1. Откройте https://www.avito.ru/professionals/api → «Получить ключи» (нужен тариф или статус профессионала).
2. Скопируйте `client_id` и `client_secret`.

## Подключение
Нужен [uv](https://docs.astral.sh/uv/). Устанавливать пакет отдельно не нужно.

**Claude Code:**
```bash
claude mcp add avito -e AVITO_CLIENT_ID=... -e AVITO_CLIENT_SECRET=... -- \
  uvx --from "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=avito" avito-mcp
```

**Claude Desktop / Cursor** (`claude_desktop_config.json`, `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "avito": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=avito", "avito-mcp"],
      "env": {
        "AVITO_CLIENT_ID": "ваш client_id",
        "AVITO_CLIENT_SECRET": "ваш client_secret"
      }
    }
  }
}
```

## Примеры вопросов
- «Сколько просмотров и контактов дали мои объявления за неделю? Какие хуже всего?»
- «Покажи непрочитанные чаты и предложи ответы.»
- «Сколько я потратил на Авито за месяц по дням?»

Лицензия MIT. Часть набора [ru-mcp](https://github.com/RoXyGeNOFF/ru-mcp).
