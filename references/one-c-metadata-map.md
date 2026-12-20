# Карта метаданных и XML-выгрузки 1С

Источник знаний: `cc-1c-skills` (см. `sources-and-versions.md`) и реальная выгрузка `xml1` (формат XML 2.21). Индексатор `archify1c.py` читает только корень выгрузки конфигуратора (`Configuration.xml`, каталоги объектов, `ConfigDumpInfo.xml`) и расширения `Extensions/<Имя>/`.

## Структура корня выгрузки

| Каталог / файл | Тип объекта | Примечание |
|---|---|---|
| `Configuration.xml` | Конфигурация (`Configuration`) или расширение (`ConfigurationExtension`) | `Properties/Name`, `Version`, `CompatibilityMode`, `ScriptVariant`, `Synonym`; `ChildObjects` перечисляет состав |
| `ConfigDumpInfo.xml` | Служебный | Необязателен; фиксируется наличие в контексте |
| `Catalogs/` | `Catalog` | Реквизиты `Attribute`, табличные части `TabularSection`, формы `Forms/` |
| `Documents/` | `Document` | `Properties/RegisterRecords` — неявные движения регистров |
| `InformationRegisters/`, `AccumulationRegisters/`, `AccountingRegisters/`, `CalculationRegisters/` | Регистры | Измерения `Dimension`, ресурсы `Resource`, `RecordModule.bsl` |
| `CommonModules/` | `CommonModule` | Модуль `Ext/Module.bsl` |
| `EventSubscriptions/` | `EventSubscription` | `Source`, `Event`, `Handler` |
| `HTTPServices/` | `HTTPService` | `RootURL`, `URLTemplate`, `Method` |
| `WebServices/` | `WebService` | В v1 только инвентаризация; операции в omissions |
| `ScheduledJobs/` | `ScheduledJob` | `MethodName`, `Ext/Schedule.xml` |
| `ExchangePlans/` | `ExchangePlan` | `Ext/Content.xml`, `Ext/ObjectModule.bsl`, `Ext/ManagerModule.bsl` |
| `DefinedTypes/` | `DefinedType` | `Properties/Type` со списком `v8:Type` |
| `Roles/` | `Role` | `Ext/Rights.xml` |
| `Subsystems/` | `Subsystem` | `Properties/Content`; вложенные подсистемы лежат в `Subsystems/<Родитель>/Subsystems/*.xml` |
| `CommonForms/`, `CommonCommands/`, `Reports/`, `DataProcessors/`, `Enums/`, `Constants/`, `BusinessProcesses/`, `Tasks/` и др. | Соответствующие типы | Каталоги перечислены в `DIR_TO_KIND` индексатора |

## Формат XML

- Корневой элемент: `<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses" ... version="2.21">`.
- Объект: первый дочерний элемент с именем типа (`<Catalog uuid="...">`, `<Document ...>`, `<HTTPService ...>`).
- `<Properties>` содержит `<Name>`, `<Synonym>` (локализованные `<v8:item>`), при необходимости специфичные поля.
- `<ChildObjects>` содержит вложенные объекты (`Attribute`, `Dimension`, `Resource`, `TabularSection`, `URLTemplate`, `Method`, `Form`, `Operation` и т. п.).
- Ссылки в полях: `CommonModule.Модуль.Метод`, `Catalog.Имя`, `Document.Имя`, `AccumulationRegister.Имя`, `cfg:DefinedType.Имя`, `cfg:CatalogObject.Имя`.

## Расширения (CFE)

- Расширение лежит в `Extensions/<Каталог>/Configuration.xml` с корневым элементом `<ConfigurationExtension>`; либо корень сам является расширением.
- Заимствованные объекты помечаются `<Properties><ObjectBelonging>Adopted</ObjectBelonging>`. В графе они получают `extension`, `adopted`, `sourceObject` и отдельный префикс идентификатора `extension:<Имя>:`.
- Файлы расширения хранятся с путями относительно корня выгрузки: `Extensions/<Каталог>/...`.

## Что индексатор НЕ разбирает в режиме `--metadata-only`

- Содержимое BSL-модулей (процедуры заполняются только трассировщиком для нужных модулей).
- Бинарные ресурсы (`CommonPictures`, `*.bin`), шаблоны (`Templates/`) и разметку форм (`Ext/Form.xml`) — перечисляются только описатели и пути модулей.
- Формат `.mdo` (выгрузка 1С:EDT) не поддерживается в v1.

## Ссылки

- `references/sources-and-versions.md`
- `references/registers.md`
- `references/http-services-and-jobs.md`
- `references/event-subscriptions.md`
- `references/exchange-plans.md`
- `references/extension-interceptions.md`
