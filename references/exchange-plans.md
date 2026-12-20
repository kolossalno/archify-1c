# Планы обмена и состав обмена

Источник: `cc-1c-skills`, `1c-ssl-skills` (обмен данными БСП) и реальная выгрузка `xml1` (9 планов обмена, включая `АвтономнаяРабота`).

## Где смотреть

- `ExchangePlans/<Имя>.xml` — описание плана обмена (`Properties/Name`, узлы, реквизиты).
- `ExchangePlans/<Имя>/Ext/Content.xml` — состав обмена:
  ```xml
  <ExchangePlanContent version="2.21">
    <Item>
      <Metadata>Document.Заказ</Metadata>
      <AutoRecord>Deny</AutoRecord>
    </Item>
    <Item>
      <Metadata>Catalog.Товары</Metadata>
      <AutoRecord>Allow</AutoRecord>
    </Item>
  </ExchangePlanContent>
  ```
- `ExchangePlans/<Имя>/Ext/ManagerModule.bsl`, `Ext/ObjectModule.bsl` — модули плана.

## Трассировка

1. Каждый `<Item><Metadata>` разбирается как ссылка `<Kind>.<Имя>` и связывается с объектом метаданных подтверждённой связью `exchangeContent` (доказательство: `Content.xml`, `xmlPath` элемента Item, `AutoRecord` в примечании).
2. Процедуры модулей плана (`ObjectModule`, `ManagerModule`) связываются с планом связью `hasProcedure`.
3. Если объект состава не найден в описателях, создаётся узел-заглушка; это должно быть отражено в отчёте.

## Ограничения

- Содержимое `Content.xml` может быть большим (в `xml1` — тысячи строк); парсер читает его потоково (`iterparse`).
- Автоматическая регистрация изменений (`AutoRecord`) — атрибут состава, а не отдельная связь выполнения; её не нужно выдавать за подтверждённый вызов кода.
- Само наличие плана обмена не доказывает, что обмен настроен в информационной базе (работает только статический анализ).
