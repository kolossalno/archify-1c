---
name: archify-1c
description: "БЕТА-ВЕРСИЯ. Архитектура и потоки данных 1С:Предприятие по XML-выгрузке и BSL: трассировка подписок на события, движений регистров, HTTP-сервисов, регламентных заданий, планов обмена, БСП 3.1.11 и перехватчиков расширений, затем проверяемая интерактивная HTML-диаграмма Archify. Использовать для задач по конфигурациям 1С, BSL, XML-выгрузкам (Catalogs, Documents, CommonModules, EventSubscriptions, HTTPServices, ScheduledJobs, ExchangePlans, Extensions) и вопросам «как устроено / какие связи / что вызывает / какие движения регистров». Не для проектов без 1С — там использовать базовый Archify."
license: Apache-2.0
metadata:
  version: "1.0.0-beta.1"
  status: "beta"
  base: "tt-a1i/archify 3.4.0 (vendor/archify)"
---

# Archify-1C (бета-версия)

> **Статус: бета-версия (`1.0.0-beta.1`).** Функциональность и интерфейсы могут меняться до стабильного релиза.

Скилл для глубокого статического разбора **1С:Предприятие** и выпуска проверяемых диаграмм Archify. Он является надстройкой над Archify v3.4.0: рантайм и правила выпуска лежат в `vendor/archify/` и **не изменяются**, а 1С-анализ и справочники — в `scripts/` и `references/`.

Если запрос не связан с 1С (проект на другом языке, без XML-выгрузки и BSL), не применяйте правила 1С — используйте базовый Archify из `vendor/archify/SKILL.md` или сообщите, что источник 1С отсутствует.

## Обязательные правила

1. **Сначала анализ, потом диаграмма.** Не рисуйте связи по догадкам: сначала индексация/трассировка, затем отчёты `EVIDENCE.md`/`OMISSIONS.md`, затем кандидат диаграммы.
2. **Проверяйте неявные связи 1С:** подписки на события (`EventSubscriptions` → `Handler`), движения и чтение регистров (`RegisterRecords`, `Движения`, менеджеры записей, запросы), HTTP-сервисы (`RootURL` + `URLTemplate` + `HTTPMethod` + `Handler`), регламентные задания (`MethodName`, `Ext/Schedule.xml`), планы обмена (`Ext/Content.xml`), вызовы общих модулей и БСП, перехватчики расширений (`&Перед`/`&После`/`&Вместо`/`&ИзменениеИКонтроль`).
3. **Только чтение.** Никогда не изменяйте и не копируйте в репозиторий корень выгрузки (включая эталонный стенд `C:\1CProj\arhify\xml1`). Кэш и результаты — в `.archify1c/` рабочей директории или в каталоге `--cache` вне выгрузки.
4. **Большие выгрузки.** Для конфигураций масштаба `xml1` (45 тыс. файлов, 1,6 ГБ, 5,77 млн строк BSL) выбирайте фокус (`--focus`) и глубину (`--depth`), не запускайте полную трассировку всех BSL без необходимости.
5. **Динамика и неподдерживаемое не угадываются.** `Выполнить`/`Вычислить` → `unresolved` + `omissions`; операции `WebServices` (SOAP) в v1 не трассируются и перечисляются в `omissions`.
6. **Выпуск только через `finalize`.** Успех — только код возврата 0 у `node vendor/archify/bin/archify.mjs finalize ... --repo-root <корень-выгрузки>`. Итоговый HTML самодостаточен и открывается офлайн.
7. **Контекст и оговорки.** В диаграмме и итоговом ответе указывайте имя/версию/режим совместимости конфигурации, состав расширений (или «расширения отсутствуют — перехватчики не анализировались»), область анализа, статический характер анализа и ключевые `omissions`.

## Рабочий процесс

### 1. Определить источник и область

- Корень выгрузки — каталог с `Configuration.xml`; расширения — `Extensions/*/Configuration.xml`.
- Если корень не задан, найдите его в проекте; если выгрузки нет — остановитесь и сообщите пользователю, не выдумывайте структуру.
- Для большой конфигурации выберите фокус: объект (`HTTPService.Exchange`, `EventSubscription.ЗаписатьВерсиюОбъекта`, `ScheduledJob.ЗагрузкаКурсовВалют`, `ExchangePlan.АвтономнаяРабота`, `Document.Заказ`, `CommonModule.Имя`) или маршрут (`"GET /exchange/{Версия}/GetIBParameters"`). При необходимости задайте глубину вызовов.

### 2. Индексация и трассировка

Команды выполняются из корня скилла `archify-1c/` (или с абсолютными путями):

```bash
python scripts/archify1c.py index <корень-выгрузки> --out .archify1c/index.json --metadata-only
python scripts/archify1c.py trace <корень-выгрузки> --focus <объект-или-маршрут> --depth 2 --out .archify1c/trace.json
python scripts/archify1c.py check .archify1c/trace.json
python scripts/archify1c.py report .archify1c/trace.json --out-dir .archify1c/report
```

- `index` по умолчанию работает в режиме `--metadata-only` (без разбора BSL/шаблонов/картинок/разметки форм); поддерживает `--focus`/`--scope`/`--depth` и `--cache <каталог>`.
- `trace` поддерживает `--focus`, `--depth`, `--bsp-version` (справочник подтверждён для БСП 3.1.11), `--cache`.
- `report` создаёт `EVIDENCE.md`, `OMISSIONS.md`, `TRACE.json`.
- Код возврата `check` 0 — граф валиден; 1 — есть нарушения; 2 — ошибка входных данных.

### 3. Прочитать доказательства и пробелы

Прочитайте `EVIDENCE.md` и `OMISSIONS.md` (или `TRACE.json`): подтверждённые связи (`confirmed`), предположения (`inferred`), неразрешённые (`unresolved`), omission-записи. Для пояснений по форматам и соглашениям используйте справочники:

| Тема | Справочник |
|---|---|
| Структура XML-выгрузки и метаданных | `references/one-c-metadata-map.md` |
| Подписки на события | `references/event-subscriptions.md` |
| Регистры, движения, запросы | `references/registers.md` |
| HTTP-сервисы, регламентные задания, web-сервисы | `references/http-services-and-jobs.md` |
| Планы обмена | `references/exchange-plans.md` |
| Расширения и перехватчики | `references/extension-interceptions.md` |
| Соглашения БСП 3.1.11 | `references/bsp-conventions.md` |
| Соответствие типов диаграмм Archify | `references/archify-diagram-mapping.md` |
| Рецепты диаграмм 1С | `references/diagram-recipes.md` |
| Ограничения и omissions | `references/analysis-limits.md` |
| Источники, версии, лицензии | `references/sources-and-versions.md` |

### 4. Выбрать диаграмму и выпустить HTML

1. Выберите тип Archify (`architecture`, `sequence`, `dataflow`, `workflow`, `lifecycle`, `erd`, `tree` и др.) по вопросу и рецепту из `references/diagram-recipes.md`.
2. Изучите схему/пример нужного типа в `vendor/archify/schemas/` и `vendor/archify/examples/`; при необходимости выполните `node vendor/archify/bin/archify.mjs guide --draft <тип>`.
3. Сформируйте кандидат в `.archify1c/<slug>/candidate.json` только из подтверждённых связей; неподтверждённое выносите в карточки/omissions.
4. Выпустите диаграмму:

```bash
node vendor/archify/bin/archify.mjs finalize <тип> .archify1c/<slug>/candidate.json .archify1c/<slug>/<slug>.html --repo-root <корень-выгрузки> --quality showcase --json
```

Образец кандидата для HTTP-сервиса → записи в регистр: `examples/http-service-exchange.architecture.json`.

5. При ненулевом коде покажите диагностику и исправьте кандидат; не выдавайте файл за готовый. После успеха сообщите путь к HTML, сводку проверки, контекст конфигурации и omissions.

## Подключение к проекту 1С

Скопируйте `AGENTS.template.md` в `AGENTS.md` проекта (или подключите его правило) и укажите корень выгрузки. Шаблон обязывает агента проверять подписки, регистры, HTTP-сервисы, регламентные задания, планы обмена, общих модульных вызовов/БСП и расширения до построения диаграммы.

## Лицензии

Archify v3.4.0 — Apache-2.0 (`vendor/archify/LICENSE`, `vendor/archify/NOTICE`). Знания `cc-1c-skills` и `1c-ssl-skills` — MIT; атрибуция в `NOTICE` и `references/sources-and-versions.md`.

## Справочники (файлы)

- `references/one-c-metadata-map.md`
- `references/event-subscriptions.md`
- `references/registers.md`
- `references/http-services-and-jobs.md`
- `references/exchange-plans.md`
- `references/extension-interceptions.md`
- `references/bsp-conventions.md`
- `references/archify-diagram-mapping.md`
- `references/diagram-recipes.md`
- `references/analysis-limits.md`
- `references/sources-and-versions.md`

- `scripts/archify1c.py`
- `vendor/archify/bin/archify.mjs`
- `examples/http-service-exchange.architecture.json`
