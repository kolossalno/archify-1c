# Archify-1C (бета-версия)

**Статус: бета-версия (`1.0.0-beta.1`).** Функциональность и интерфейсы могут меняться до стабильного релиза.

Агентский скилл для глубокого статического анализа архитектуры и потоков данных **1С:Предприятие** по XML-выгрузке и BSL с выпуском проверяемых интерактивных HTML-диаграмм через неизменённый [Archify](https://github.com/tt-a1i/archify) v3.4.0.

## Возможности

- Индексация XML-выгрузки конфигурации 1С: объекты метаданных, реквизиты, табличные части, формы, модули, расширения CFE, `ConfigDumpInfo.xml`.
- Трассировка неявных связей:
  - подписки на события (`EventSubscriptions`, `TypeSet`/`DefinedType`, `Handler`);
  - движения и чтение регистров (`RegisterRecords`, `Движения`, менеджеры записей, запросы);
  - HTTP-сервисы (`RootURL` + `URLTemplate` + `HTTPMethod` + `Handler`);
  - регламентные задания (`MethodName`, `Ext/Schedule.xml`);
  - планы обмена (`Ext/Content.xml`);
  - общие модули и БСП 3.1.11 (`public_api` / `hook` / `internal`, `bspMechanism`);
  - перехватчики расширений (`&Перед` / `&После` / `&Вместо` / `&ИзменениеИКонтроль`).
- Уровни достоверности связей, omissions для динамических вызовов и web-сервисов, выборочный анализ (`--focus`, `--depth`).
- Отчёты `EVIDENCE.md`, `OMISSIONS.md`, `TRACE.json` и примеры кандидатов диаграмм для `archify finalize`.

## Быстрый старт

```bash
python -X utf8 scripts/archify1c.py index <корень-выгрузки> --out .archify1c/index.json --metadata-only
python -X utf8 scripts/archify1c.py trace <корень-выгрузки> --focus HTTPService.Exchange --depth 2 --out .archify1c/trace.json
python -X utf8 scripts/archify1c.py report .archify1c/trace.json --out-dir .archify1c/report
```

Выпуск диаграммы:

```bash
node vendor/archify/bin/archify.mjs finalize architecture candidate.json diagram.html --repo-root <корень-выгрузки> --quality showcase --json
```

Правила для агентов — в `SKILL.md`, `AGENTS.template.md` и каталоге `references/`.

## Требования

- Python 3 (только стандартная библиотека).
- Node.js >= 18 для `vendor/archify/`.

## Лицензии и атрибуция

- Archify v3.4.0 — Apache-2.0 (`vendor/archify/LICENSE`, `vendor/archify/NOTICE`).
- Знания по метаданным 1С — `cc-1c-skills` (MIT).
- Знания по БСП 3.1.11 — `1c-ssl-skills` (MIT).

Подробности: `NOTICE`, `references/sources-and-versions.md`.
