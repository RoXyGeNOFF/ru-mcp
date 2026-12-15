# onec-mcp — MCP-сервер для 1С:Предприятие

Подключает 1С:Предприятие к Claude, Cursor и другим клиентам [MCP](https://modelcontextprotocol.io): ИИ-ассистент сам читает данные кабинета и отвечает на вопросы.

## Инструменты
| Инструмент | Что делает |
|---|---|
| `onec_entities` | Список опубликованных объектов 1С. prefix: Catalog_, Document_, InformationRegister_, |
| `onec_fields` | Поля объекта (имя и тип), например Catalog_Номенклатура или Document_РеализацияТоваровУслуг |
| `onec_query` | Выборка из 1С (OData). entity — имя набора, например Catalog_Контрагенты |
| `onec_get` | Один объект по Ref_Key (GUID) |
| `onec_register_balance` | Остатки регистра накопления (виртуальная таблица Balance) |
| `onec_create` | Создать объект: справочник, документ (непроведённым) или запись. data — поля как в onec_fields; |
| `onec_update` | Изменить поля объекта по Ref_Key (PATCH, меняются только переданные поля) |
| `onec_post_document` | Провести документ (или отменить проведение при unpost=true). document — Document_… |

### Запись (выключена по умолчанию)
`ONEC_ALLOW_WRITE=1` включает: `onec_create`, `onec_update`, `onec_post_document` — создание и изменение объектов, проведение документов.

## Где взять доступ
1. Опубликуйте базу на веб-сервере (Конфигуратор → Администрирование → Публикация на веб-сервере, галочка «Публиковать стандартный интерфейс OData»).
2. Задайте состав объектов OData: обработка «Настройка автоматического REST-сервиса» или из кода `УстановитьСоставСтандартногоИнтерфейсаOData(...)`.
3. Заведите в 1С отдельного пользователя для API с минимально нужными правами.
4. Проверьте в браузере: `http://сервер/база/odata/standard.odata/$metadata`.

## Подключение
Нужен [uv](https://docs.astral.sh/uv/). Устанавливать пакет отдельно не нужно.

**Claude Code:**
```bash
claude mcp add onec -e ONEC_ODATA_URL=... -e ONEC_USER=... -e ONEC_PASSWORD=... -- \
  uvx --from "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=onec" onec-mcp
```

**Claude Desktop / Cursor** (`claude_desktop_config.json`, `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "onec": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=onec", "onec-mcp"],
      "env": {
        "ONEC_ODATA_URL": "http://server/base/odata/standard.odata",
        "ONEC_USER": "api",
        "ONEC_PASSWORD": "пароль"
      }
    }
  }
}
```

## Примеры вопросов
- «Найди контрагента «Ромашка» и покажи последние 10 реализаций ему.»
- «Какие остатки по складу «Основной» на начало месяца?»
- «Какие поля есть у документа «Поступление товаров»?»

Лицензия MIT. Часть набора [ru-mcp](https://github.com/RoXyGeNOFF/ru-mcp).
