import unittest

import common  # noqa: F401
from archify1c.bsl import analyze_bsl

SOURCE = '''// Комментарий: РегистрыСведений.Комментарийный.СоздатьМенеджерЗаписи()
Процедура ПередЗаписью(Отказ) Экспорт
    Движения.ТоварыНаСкладах.Записать();
    Запрос = Новый Запрос;
    Запрос.Текст = "ВЫБРАТЬ
    |* ИЗ РегистрСведений.КурсыВалют КАК Курсы";
    // РегистрыСведений.КурсыВалют.СоздатьМенеджерЗаписи() — это комментарий
    Текст = "РегистрыСведений.Строковый.СоздатьМенеджерЗаписи()";
    Менеджер = РегистрыСведений.КурсыВалют.СоздатьМенеджерЗаписи();
    ОбщегоНазначения.ЗначениеРеквизитаОбъекта(ЭтотОбъект, "Статус");
    Выполнить("Тест()");
КонецПроцедуры

Функция ПолучитьКурс(Код) Экспорт
    Возврат 90;
КонецФункции

&После("ПередЗаписью")
Процедура Расш1_После(Отказ) Экспорт
    Сообщить("После");
КонецПроцедуры
'''


class BslTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = analyze_bsl(SOURCE, "CommonModule.Тест")

    def test_procedures_and_lines(self):
        names = [p["name"] for p in self.res["procedures"]]
        self.assertEqual(names, ["ПередЗаписью", "ПолучитьКурс", "Расш1_После"])
        first = self.res["procedures"][0]
        self.assertEqual(first["kind"], "procedure")
        self.assertEqual(first["lineStart"], 2)
        self.assertEqual(first["lineEnd"], 12)
        self.assertEqual(self.res["procedures"][1]["kind"], "function")
        self.assertEqual(self.res["procedures"][2]["lineStart"], 19)

    def test_calls_ignore_comments_and_strings(self):
        calls = [(c["module"], c["method"], c["line"]) for c in self.res["calls"]]
        self.assertIn(("ОбщегоНазначения", "ЗначениеРеквизитаОбъекта", 10), calls)
        self.assertNotIn("Комментарийный", str(calls))
        self.assertNotIn("Строковый", str(calls))
        self.assertFalse(any(c["module"] == "РегистрыСведений" for c in self.res["calls"]))

    def test_register_writes_and_query_reads(self):
        writes = self.res["registerWrites"]
        self.assertTrue(any(w["register"] == "ТоварыНаСкладах" and w["mechanism"] == "Движения" and w["line"] == 3 for w in writes))
        self.assertTrue(any(w["register"] == "КурсыВалют" and "СоздатьМенеджерЗаписи" in w["mechanism"] and w["line"] == 9 for w in writes))
        self.assertFalse(any(w["register"] in ("Комментарийный", "Строковый") for w in writes))
        reads = self.res["registerReads"]
        self.assertTrue(any(r["register"] == "КурсыВалют" and r["mechanism"] == "query" and r["line"] == 5 for r in reads))
        self.assertFalse(any(r["register"] in ("Комментарийный", "Строковый") for r in reads))

    def test_dynamic_and_annotations(self):
        dyn = self.res["dynamicCalls"]
        self.assertEqual(len(dyn), 1)
        self.assertEqual(dyn[0]["name"], "Выполнить")
        self.assertEqual(dyn[0]["line"], 11)
        self.assertEqual(dyn[0]["owner"], "ПередЗаписью")
        anns = self.res["annotations"]
        self.assertEqual(len(anns), 1)
        self.assertEqual(anns[0]["kind"], "after")
        self.assertEqual(anns[0]["target"], "ПередЗаписью")
        self.assertEqual(anns[0]["procedure"], "Расш1_После")
        self.assertEqual(anns[0]["line"], 18)

    def test_identifiers_cyrillic_and_english_keywords(self):
        res = analyze_bsl("Procedure Test()\nEndProcedure\n", "M")
        self.assertEqual([p["name"] for p in res["procedures"]], ["Test"])


if __name__ == "__main__":
    unittest.main()
