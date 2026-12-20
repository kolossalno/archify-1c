"""Generates committed synthetic fixtures for archify-1c tests (run once)."""
import os
import shutil
from pathlib import Path

ROOT = Path(r"C:\1CProj\arhify\archify-1c\fixtures")

HEAD = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses" '
        'xmlns:v8="http://v8.1c.ru/8.1/data/core" '
        'xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config" '
        'xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="2.21">\n')


def write(rel, text, encoding="utf-8", bom=False, root=None):
    base = ROOT if root is None else root
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\r\n", "\n")
    if bom:
        data = data.encode("utf-8-sig")
    else:
        data = data.encode(encoding)
    p.write_bytes(data)


def synonym(ru):
    return (f"<Synonym><v8:item><v8:lang>ru</v8:lang><v8:content>{ru}</v8:content>"
            f"</v8:item></Synonym>")


def config_xml(name, objs, version="1.0.0.1", compat="Version8_3_24"):
    children = "\n".join(f"    <{k}>{v}</{k}>" for k, v in objs)
    return (HEAD + f"<Configuration uuid=\"11111111-1111-1111-1111-111111111111\">\n"
            f"  <Properties><Name>{name}</Name>{synonym('Тестовая конфигурация')}"
            f"<Version>{version}</Version><CompatibilityMode>{compat}</CompatibilityMode>"
            f"<ScriptVariant>Russian</ScriptVariant></Properties>\n"
            f"  <ChildObjects>\n{children}\n  </ChildObjects>\n</Configuration>\n</MetaDataObject>\n")


def simple_obj(kind, name, extra_props="", child="", synonym_text=None):
    syn = synonym(synonym_text or name)
    return (HEAD + f"<{kind} uuid=\"22222222-2222-2222-2222-222222222222\">\n"
            f"  <Properties><Name>{name}</Name>{syn}{extra_props}</Properties>\n"
            f"{child}</{kind}>\n</MetaDataObject>\n")


def build_base():
    root = ROOT / "base"
    if root.exists():
        shutil.rmtree(root)
    objs = [
        ("Catalog", "Товары"),
        ("Document", "Заказ"),
        ("InformationRegister", "КурсыВалют"),
        ("AccumulationRegister", "ТоварыНаСкладах"),
        ("CommonModule", "ЗаказыСервер"),
        ("CommonModule", "ОбщегоНазначения"),
        ("CommonModule", "ОбщегоНазначенияПереопределяемый"),
        ("CommonModule", "РаботаСКурсамиВалют"),
        ("CommonModule", "ВерсионированиеОбъектовСобытия"),
        ("CommonModule", "ДлительныеОперации"),
        ("EventSubscription", "ЗаписатьВерсиюОбъекта"),
        ("HTTPService", "Exchange"),
        ("ScheduledJob", "ЗагрузкаКурсовВалют"),
        ("ExchangePlan", "АвтономнаяРабота"),
        ("DefinedType", "ВерсионируемыеДанныеОбъект"),
        ("Role", "Администратор"),
        ("Subsystem", "Продажи"),
        ("WebService", "LegacyService"),
    ]
    write("Configuration.xml", config_xml("ТестоваяКонфигурация", objs), root=root)
    write("ConfigDumpInfo.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<ConfigDumpInfo xmlns="http://v8.1c.ru/8.3/xcf/dumpinfo" version="2.21"/>\n', root=root)

    write("Catalogs/Товары.xml", simple_obj(
        "Catalog", "Товары",
        child='  <ChildObjects>\n'
              '    <Attribute uuid="1"><Properties><Name>Артикул</Name></Properties></Attribute>\n'
              '    <TabularSection uuid="2"><Properties><Name>Штрихкоды</Name></Properties></TabularSection>\n'
              '  </ChildObjects>\n'), root=root)
    write("Catalogs/Товары/Ext/ManagerModule.bsl", "// Менеджер товаров\n", root=root)

    write("Documents/Заказ.xml", simple_obj(
        "Document", "Заказ",
        extra_props='<RegisterRecords><xr:Item xsi:type="xr:MDObjectRef">AccumulationRegister.ТоварыНаСкладах</xr:Item></RegisterRecords>',
        child='  <ChildObjects>\n'
              '    <Attribute uuid="1"><Properties><Name>Контрагент</Name></Properties></Attribute>\n'
              '    <TabularSection uuid="2"><Properties><Name>Товары</Name></Properties></TabularSection>\n'
              '  </ChildObjects>\n'), root=root)
    write("Documents/Заказ/Ext/ObjectModule.bsl",
          "Процедура ПередЗаписью(Отказ) Экспорт\n"
          "    // Движения объявлены в метаданных: AccumulationRegister.ТоварыНаСкладах\n"
          "    Движения.ТоварыНаСкладах.Записать();\n"
          "КонецПроцедуры\n\n"
          "Процедура ОбработкаПроведения(Отказ) Экспорт\n"
          "    Запрос = Новый Запрос;\n"
          "    Запрос.Текст = \"ВЫБРАТЬ * ИЗ РегистрСведений.КурсыВалют КАК Курсы\";\n"
          "    // РегистрыСведений.КурсыВалют.СоздатьМенеджерЗаписи() — комментарий, не связь\n"
          "    Результат = Запрос.Выполнить();\n"
          "    ЗаказыСервер.ОбработатьЗаказ(ЭтотОбъект);\n"
          "КонецПроцедуры\n", root=root)
    write("Documents/Заказ/Forms/ФормаДокумента.xml",
          simple_obj("Form", "ФормаДокумента", extra_props="<FormType>Managed</FormType>"), root=root)
    write("Documents/Заказ/Forms/ФормаДокумента/Ext/Form.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" version="2.21"/>\n', root=root)
    write("Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl",
          "Процедура ПриСозданииНаСервере(Отказ, СтандартнаяОбработка) Экспорт\n"
          "    ЗаказыСервер.ОбработатьЗаказ(Объект);\n"
          "КонецПроцедуры\n", root=root)

    write("InformationRegisters/КурсыВалют.xml", simple_obj("InformationRegister", "КурсыВалют"), root=root)
    write("AccumulationRegisters/ТоварыНаСкладах.xml", simple_obj("AccumulationRegister", "ТоварыНаСкладах"), root=root)

    common = {
        "ЗаказыСервер": (
            "// Комментарий: РегистрыСведений.КурсыВалют.СоздатьМенеджерЗаписи() не должен считаться связью\n"
            "Функция ОбработатьЗаказ(Заказ) Экспорт\n"
            "    Значение = ОбщегоНазначения.ЗначениеРеквизитаОбъекта(Заказ, \"Статус\");\n"
            "    ЗаписатьКурс();\n"
            "    Задание = ДлительныеОперации.ВыполнитьВФоне(\"Тест\", Неопределено);\n"
            "    Возврат Значение;\n"
            "КонецФункции\n\n"
            "Процедура ЗаписатьКурс() Экспорт\n"
            "    МенеджерЗаписи = РегистрыСведений.КурсыВалют.СоздатьМенеджерЗаписи();\n"
            "    МенеджерЗаписи.Период = ТекущаяДата();\n"
            "    МенеджерЗаписи.Валюта = \"USD\";\n"
            "    МенеджерЗаписи.Курс = 90;\n"
            "    МенеджерЗаписи.Записать();\n"
            "КонецПроцедуры\n\n"
            "Процедура ДинамическийВызов(ИмяМетода) Экспорт\n"
            "    Выполнить(ИмяМетода + \"()\");\n"
            "КонецПроцедуры\n"
        ),
        "ОбщегоНазначения": (
            "Функция ЗначениеРеквизитаОбъекта(Объект, ИмяРеквизита) Экспорт\n"
            "    Возврат Неопределено;\n"
            "КонецФункции\n"
        ),
        "ОбщегоНазначенияПереопределяемый": (
            "Процедура ПриНачалеРаботыСистемы() Экспорт\n"
            "КонецПроцедуры\n"
        ),
        "РаботаСКурсамиВалют": (
            "Процедура ЗагрузитьАктуальныйКурс() Экспорт\n"
            "    Курс = ПолучитьКурс(\"USD\");\n"
            "КонецПроцедуры\n\n"
            "Функция ПолучитьКурс(Код) Экспорт\n"
            "    Возврат 90;\n"
            "КонецФункции\n"
        ),
        "ВерсионированиеОбъектовСобытия": (
            "Процедура ЗаписатьВерсиюОбъекта(Источник, Отказ) Экспорт\n"
            "    Версия = ОбщегоНазначения.ЗначениеРеквизитаОбъекта(Источник, \"Версия\");\n"
            "КонецПроцедуры\n"
        ),
        "ДлительныеОперации": (
            "Функция ВыполнитьВФоне(ИмяМетода, Параметры) Экспорт\n"
            "    Возврат Неопределено;\n"
            "КонецФункции\n"
        ),
    }
    for name, bsl_text in common.items():
        write(f"CommonModules/{name}.xml", simple_obj("CommonModule", name), root=root)
        write(f"CommonModules/{name}/Ext/Module.bsl", bsl_text, root=root)

    write("DefinedTypes/ВерсионируемыеДанныеОбъект.xml", simple_obj(
        "DefinedType", "ВерсионируемыеДанныеОбъект",
        extra_props="<Type><v8:Type>cfg:CatalogObject.Товары</v8:Type>"
                    "<v8:Type>cfg:DocumentObject.Заказ</v8:Type></Type>"), root=root)

    write("EventSubscriptions/ЗаписатьВерсиюОбъекта.xml", simple_obj(
        "EventSubscription", "ЗаписатьВерсиюОбъекта",
        extra_props="<Source><v8:TypeSet>cfg:DefinedType.ВерсионируемыеДанныеОбъект</v8:TypeSet></Source>"
                    "<Event>BeforeWrite</Event>"
                    "<Handler>CommonModule.ВерсионированиеОбъектовСобытия.ЗаписатьВерсиюОбъекта</Handler>"), root=root)

    http = (HEAD +
            "<HTTPService uuid=\"33333333-3333-3333-3333-333333333333\">\n"
            "  <Properties><Name>Exchange</Name>" + synonym("Exchange") + "<RootURL>exchange</RootURL></Properties>\n"
            "  <ChildObjects>\n"
            "    <URLTemplate uuid=\"1\"><Properties><Name>Версия</Name><Template>/version</Template></Properties>\n"
            "      <ChildObjects><Method uuid=\"11\"><Properties><Name>get</Name><HTTPMethod>GET</HTTPMethod><Handler>ПолучитьВерсию_GET</Handler></Properties></Method></ChildObjects>\n"
            "    </URLTemplate>\n"
            "    <URLTemplate uuid=\"2\"><Properties><Name>ПараметрыИБ</Name><Template>/{Версия}/GetIBParameters</Template></Properties>\n"
            "      <ChildObjects><Method uuid=\"21\"><Properties><Name>get</Name><HTTPMethod>GET</HTTPMethod><Handler>ПолучитьПараметрыИБ_GET</Handler></Properties></Method></ChildObjects>\n"
            "    </URLTemplate>\n"
            "    <URLTemplate uuid=\"3\"><Properties><Name>Сломанный</Name><Template>/broken/{Ид}</Template></Properties>\n"
            "      <ChildObjects><Method uuid=\"31\"><Properties><Name>post</Name><HTTPMethod>POST</HTTPMethod><Handler>НетТакогоМетода_POST</Handler></Properties></Method></ChildObjects>\n"
            "    </URLTemplate>\n"
            "  </ChildObjects>\n"
            "</HTTPService>\n</MetaDataObject>\n")
    write("HTTPServices/Exchange.xml", http, root=root)
    write("HTTPServices/Exchange/Ext/Module.bsl",
          "Функция ПолучитьВерсию_GET(Запрос) Экспорт\n"
          "    Возврат \"1.0\";\n"
          "КонецФункции\n\n"
          "Функция ПолучитьПараметрыИБ_GET(Запрос) Экспорт\n"
          "    ЗаказыСервер.ОбработатьЗаказ(Запрос);\n"
          "    Возврат Неопределено;\n"
          "КонецФункции\n", root=root)

    write("ScheduledJobs/ЗагрузкаКурсовВалют.xml", simple_obj(
        "ScheduledJob", "ЗагрузкаКурсовВалют",
        extra_props="<MethodName>CommonModule.РаботаСКурсамиВалют.ЗагрузитьАктуальныйКурс</MethodName>"
                    "<Use>true</Use><Predefined>true</Predefined>"), root=root)
    write("ScheduledJobs/ЗагрузкаКурсовВалют/Ext/Schedule.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n<Schedule xmlns="http://v8.1c.ru/8.3/xcf/extrnprops" version="2.21"><Second>0</Second></Schedule>\n', root=root)

    write("ExchangePlans/АвтономнаяРабота.xml", simple_obj(
        "ExchangePlan", "АвтономнаяРабота", extra_props="<ThisNode>node</ThisNode>"), root=root)
    write("ExchangePlans/АвтономнаяРабота/Ext/Content.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<ExchangePlanContent xmlns="http://v8.1c.ru/8.3/xcf/extrnprops" version="2.21">\n'
          '  <Item><Metadata>Document.Заказ</Metadata><AutoRecord>Deny</AutoRecord></Item>\n'
          '  <Item><Metadata>Catalog.Товары</Metadata><AutoRecord>Allow</AutoRecord></Item>\n'
          '  <Item><Metadata>InformationRegister.КурсыВалют</Metadata><AutoRecord>Deny</AutoRecord></Item>\n'
          '</ExchangePlanContent>\n', root=root)
    write("ExchangePlans/АвтономнаяРабота/Ext/ManagerModule.bsl",
          "Процедура ЗаполнитьПравилаОбмена() Экспорт\n"
          "КонецПроцедуры\n", root=root)
    write("ExchangePlans/АвтономнаяРабота/Ext/ObjectModule.bsl",
          "Процедура ПередЗаписью(Отказ) Экспорт\n"
          "КонецПроцедуры\n", root=root)

    write("WebServices/LegacyService.xml", simple_obj(
        "WebService", "LegacyService",
        child='  <ChildObjects>\n'
              '    <Operation uuid="1"><Properties><Name>Sync</Name></Properties></Operation>\n'
              '  </ChildObjects>\n'), root=root)
    write("WebServices/LegacyService/Ext/Module.bsl",
          "Функция Sync(Данные) Экспорт\n"
          "    Возврат Истина;\n"
          "КонецФункции\n", root=root)

    write("Roles/Администратор.xml", simple_obj("Role", "Администратор"), root=root)
    write("Roles/Администратор/Ext/Rights.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n<Rights xmlns="http://v8.1c.ru/8.2/roles" version="2.21"/>\n', root=root)

    subsystem = (HEAD + "<Subsystem uuid=\"44444444-4444-4444-4444-444444444444\">\n"
                 "  <Properties><Name>Продажи</Name>" + synonym("Продажи") + "\n"
                 "    <Content>\n"
                 "      <xr:Item xsi:type=\"xr:MDObjectRef\">Catalog.Товары</xr:Item>\n"
                 "      <xr:Item xsi:type=\"xr:MDObjectRef\">Document.Заказ</xr:Item>\n"
                 "      <xr:Item xsi:type=\"xr:MDObjectRef\">HTTPService.Exchange</xr:Item>\n"
                 "      <xr:Item xsi:type=\"xr:MDObjectRef\">EventSubscription.ЗаписатьВерсиюОбъекта</xr:Item>\n"
                 "      <xr:Item xsi:type=\"xr:MDObjectRef\">ScheduledJob.ЗагрузкаКурсовВалют</xr:Item>\n"
                 "      <xr:Item xsi:type=\"xr:MDObjectRef\">ExchangePlan.АвтономнаяРабота</xr:Item>\n"
                 "    </Content>\n"
                 "  </Properties>\n</Subsystem>\n</MetaDataObject>\n")
    write("Subsystems/Продажи.xml", subsystem, root=root)
    write("Subsystems/Продажи/Ext/CommandInterface.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n<CommandInterface xmlns="http://v8.1c.ru/8.3/xcf/extrnprops" version="2.21"/>\n', root=root)


def build_cfe():
    root = ROOT / "cfe"
    if root.exists():
        shutil.rmtree(root)
    write("Configuration.xml", config_xml("ТестоваяКонфигурация", [("Document", "Заказ"), ("Catalog", "Товары")]), root=root)
    write("ConfigDumpInfo.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<ConfigDumpInfo xmlns="http://v8.1c.ru/8.3/xcf/dumpinfo" version="2.21"/>\n', root=root)
    write("Documents/Заказ.xml", simple_obj("Document", "Заказ"), root=root)
    write("Documents/Заказ/Ext/ObjectModule.bsl",
          "Процедура ПередЗаписью(Отказ) Экспорт\n"
          "    // Оригинальный обработчик основной конфигурации\n"
          "КонецПроцедуры\n", root=root)
    write("Catalogs/Товары.xml", simple_obj("Catalog", "Товары"), root=root)

    ext = "Extensions/Расширение1"
    ext_cfg = (HEAD + "<ConfigurationExtension uuid=\"55555555-5555-5555-5555-555555555555\">\n"
               "  <Properties><Name>Расширение1</Name>" + synonym("Расширение 1") +
               "<Version>1.0.0.1</Version><CompatibilityMode>Version8_3_24</CompatibilityMode>"
               "<ConfigurationExtensionCompatibilityMode>Version8_3_24</ConfigurationExtensionCompatibilityMode>"
               "<ConfigurationExtensionPurpose>Customization</ConfigurationExtensionPurpose></Properties>\n"
               "  <ChildObjects>\n"
               "    <Document>Заказ</Document>\n"
               "    <Catalog>Дополнительный</Catalog>\n"
               "  </ChildObjects>\n"
               "</ConfigurationExtension>\n</MetaDataObject>\n")
    write(f"{ext}/Configuration.xml", ext_cfg, root=root)
    write(f"{ext}/Documents/Заказ.xml", simple_obj(
        "Document", "Заказ",
        extra_props="<ObjectBelonging>Adopted</ObjectBelonging>"), root=root)
    write(f"{ext}/Documents/Заказ/Ext/ObjectModule.bsl",
          "&После(\"ПередЗаписью\")\n"
          "Процедура Расш1_ПередЗаписьюПосле(Отказ) Экспорт\n"
          "    Сообщить(\"После\");\n"
          "КонецПроцедуры\n", root=root)
    write(f"{ext}/Catalogs/Дополнительный.xml", simple_obj(
        "Catalog", "Дополнительный",
        extra_props="<ObjectBelonging>Own</ObjectBelonging>"), root=root)


def build_encodings():
    root = ROOT / "encodings"
    if root.exists():
        shutil.rmtree(root)
    write("Configuration.xml", config_xml("Кодировки", [("CommonModule", "РусскийМодуль"), ("CommonModule", "БомМодуль")]), root=root)
    # XML with UTF-8 BOM
    write("CommonModules/РусскийМодуль.xml", simple_obj("CommonModule", "РусскийМодуль"), root=root, bom=True)
    write("CommonModules/БомМодуль.xml", simple_obj("CommonModule", "БомМодуль"), root=root, bom=True)
    # BSL in Windows-1251 (no BOM) with Russian identifiers and string literal
    text = ("Процедура ПриветМир() Экспорт\n"
            "    Сообщить(\"Привет, мир\");\n"
            "    // Комментарий с кириллицей\n"
            "КонецПроцедуры\n")
    write("CommonModules/РусскийМодуль/Ext/Module.bsl", text, root=root, encoding="cp1251")
    write("CommonModules/БомМодуль/Ext/Module.bsl", text, root=root, bom=True)


def build_damaged():
    root = ROOT / "damaged"
    if root.exists():
        shutil.rmtree(root)
    write("Configuration.xml", config_xml("Повреждённая", [("Catalog", "Битый")]), root=root)
    write("Catalogs/Битый.xml", HEAD + "<Catalog uuid=\"1\"><Properties><Name>Битый</Name>", root=root)


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    build_base()
    build_cfe()
    build_encodings()
    build_damaged()
    print("fixtures built")
