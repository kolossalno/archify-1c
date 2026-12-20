# HTTP-сервисы, регламентные задания и web-сервисы

Источник: `cc-1c-skills`, `1c-ssl-skills` (соглашения БСП) и реальная выгрузка `xml1` (5 HTTP-сервисов, 123 регламентных задания, 14 web-сервисов).

## HTTP-сервисы (`HTTPServices/`)

XML-описание `HTTPServices/<Имя>.xml`:

```xml
<HTTPService uuid="...">
  <Properties>
    <Name>Exchange</Name>
    <RootURL>exchange</RootURL>
  </Properties>
  <ChildObjects>
    <URLTemplate uuid="...">
      <Properties>
        <Name>ПараметрыИБ</Name>
        <Template>/{Версия}/GetIBParameters</Template>
      </Properties>
      <ChildObjects>
        <Method uuid="...">
          <Properties>
            <Name>get</Name>
            <HTTPMethod>GET</HTTPMethod>
            <Handler>ПолучитьПараметрыИБ_GET</Handler>
          </Properties>
        </Method>
      </ChildObjects>
    </URLTemplate>
  </ChildObjects>
</HTTPService>
```

Полный маршрут: `<HTTPMethod> /<RootURL><Template>`, например `GET /exchange/{Версия}/GetIBParameters`.
Модуль сервиса: `HTTPServices/<Имя>/Ext/Module.bsl`. Обработчик ищется по имени `Handler` в процедурах/функциях модуля. Если обработчик или модуль не найден — связь `handlesRoute` получает `confidence: unresolved`, omission `routeHandlerNotFound`.

### Пример из xml1

- `HTTPServices/Exchange.xml`, `RootURL = exchange`, шаблон `/{Версия}/GetIBParameters`, метод `GET`, обработчик `ПолучитьПараметрыИБ_GET`.
- `HTTPServices/Exchange/Ext/Module.bsl`: `Функция ПолучитьПараметрыИБ_GET(Запрос)` (строка 25 в xml1).

## Регламентные задания (`ScheduledJobs/`)

XML `ScheduledJobs/<Имя>.xml`:

```xml
<ScheduledJob uuid="...">
  <Properties>
    <Name>ЗагрузкаКурсовВалют</Name>
    <MethodName>CommonModule.РаботаСКурсамиВалют.ЗагрузитьАктуальныйКурс</MethodName>
    <Use>true</Use>
    <Predefined>true</Predefined>
  </Properties>
</ScheduledJob>
```

Расписание: `ScheduledJobs/<Имя>/Ext/Schedule.xml` (подключается как доказательство).
Связь `runsOnSchedule` идёт от задания к процедуре общего модуля. Если процедура или модуль не найдены — `unresolved` + omission `handlerNotFound`.

## Механизмы БСП

Вызовы модулей `ДлительныеОперации` и `ФоновыеЗадания` (и клиентских вариантов) помечаются связью `bspMechanism` с указанием роли и версии справочника БСП; см. `references/bsp-conventions.md`.

## Web-сервисы (`WebServices/`)

В v1 `WebServices` только инвентаризируются (имя, операции `Operation`). Их SOAP-операции не трассируются и фиксируются в omissions (`unsupportedTracing`) — диаграмма не должна создавать ложное впечатление о покрытии.
