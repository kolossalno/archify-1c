# Подписки на события 1С

Источник: `cc-1c-skills` (структура XML-выгрузки) и реальная выгрузка `xml1` (463 подписки).

## Где смотреть

- `EventSubscriptions/<Имя>.xml` — описание подписки.
- `CommonModules/<Модуль>/Ext/Module.bsl` — модуль-обработчик (обычно общий модуль).

## Структура XML

```xml
<EventSubscription uuid="...">
  <Properties>
    <Name>ЗаписатьВерсиюОбъекта</Name>
    <Source>
      <v8:TypeSet>cfg:DefinedType.ВерсионируемыеДанныеОбъект</v8:TypeSet>
    </Source>
    <Event>BeforeWrite</Event>
    <Handler>CommonModule.ВерсионированиеОбъектовСобытия.ЗаписатьВерсиюОбъекта</Handler>
  </Properties>
</EventSubscription>
```

- `Source/v8:TypeSet` может задавать определяемый тип `cfg:DefinedType.<Имя>`; состав определяемого типа находится в `DefinedTypes/<Имя>.xml`, `Properties/Type/v8:Type` (например, `cfg:CatalogObject.Товары`, `cfg:DocumentObject.Заказ`).
- `Handler` имеет формат `CommonModule.<Модуль>.<Метод>`.
- `Event` — имя события (например, `BeforeWrite`, `AfterWrite`, `OnWrite` и др.).

## Как трассировать

1. Прочитать подписку, зафиксировать `Event`, `Handler`, `Source`.
2. Раскрыть определяемый тип через `DefinedType.typeRefs` и перечислить входящие в него объекты (`resolvedSourceTypes` / `sourceObjectTypes`).
3. Найти модуль `CommonModule.<Модуль>` в списке модулей выгрузки.
4. Найти процедуру/функцию `<Метод>` в BSL-модуле (по токенизатору, без учёта регистра).
5. Создать связь `subscribes` от подписки к процедуре с доказательствами: XML `Properties/Handler`, `Properties/Event`, диапазон строк процедуры.

## Ошибки и пробелы

- Модуль не найден → связь `unresolved`, omission `handlerNotFound`.
- Процедура не найдена в модуле → связь `unresolved`, omission `handlerNotFound`.
- Динамический вызов внутри обработчика (`Выполнить`, `Вычислить`) → `unresolved` и omission `unresolvedDynamicCall`.

## Типичные ловушки

- Не путать подписки с обработчиками форм (`&НаКлиенте`, `&НаСервере`) — это разные механизмы.
- Подписка может быть только объявлением без явного вызова в коде; её нельзя пропускать при обзоре архитектуры.
- В выгрузке с расширением подписка расширения должна трассироваться отдельно с пометкой `extension`.
