import unittest

import common
from archify1c.schema import check_graph
from archify1c.tracer import build_trace, classify_bsp_module


class TracerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = common.FIXTURES / "base"
        cls.graph = build_trace(str(cls.root), depth=5)

    def test_schema_valid_and_confirmed_edges_have_existing_files(self):
        res = check_graph(self.graph)
        self.assertTrue(res["valid"], res["errors"])
        for e in self.graph["edges"]:
            if e["confidence"] != "confirmed":
                continue
            self.assertTrue(e["evidence"], e["id"])
            for ev in e["evidence"]:
                self.assertTrue(ev.get("file"), e["id"])
                self.assertTrue((self.root / ev["file"]).exists(), (e["id"], ev["file"]))

    def test_subscription_and_defined_type(self):
        edges = common.find_edges(self.graph, kind="subscribes", confidence="confirmed")
        self.assertEqual(len(edges), 1)
        e = edges[0]
        self.assertEqual(e["to"], "procedure:CommonModule.ВерсионированиеОбъектовСобытия.ЗаписатьВерсиюОбъекта")
        files = {ev["file"] for ev in e["evidence"]}
        self.assertIn("EventSubscriptions/ЗаписатьВерсиюОбъекта.xml", files)
        self.assertIn("CommonModules/ВерсионированиеОбъектовСобытия/Ext/Module.bsl", files)
        self.assertTrue(any(ev.get("xmlPath", "").endswith("/Handler") for ev in e["evidence"]))
        self.assertTrue(any(ev.get("lines", {}).get("from", 0) >= 1 for ev in e["evidence"]))
        dt = common.find_edges(self.graph, kind="usesDefinedType", confidence="confirmed")
        self.assertEqual(len(dt), 1)
        self.assertEqual(dt[0]["to"], "object:DefinedType.ВерсионируемыеДанныеОбъект")
        sub = next(o for o in self.graph["objects"] if o["id"] == "object:EventSubscription.ЗаписатьВерсиюОбъекта")
        self.assertIn("cfg:CatalogObject.Товары", sub["sourceObjectTypes"])
        self.assertIn("cfg:DocumentObject.Заказ", sub["sourceObjectTypes"])

    def test_registers_metadata_and_bsl_and_queries(self):
        meta_writes = [e for e in common.find_edges(self.graph, kind="writes", confidence="confirmed")
                       if e["from"] == "object:Document.Заказ"]
        self.assertTrue(meta_writes)
        mw = meta_writes[0]
        self.assertEqual(mw["to"], "object:AccumulationRegister.ТоварыНаСкладах")
        self.assertTrue(mw.get("implicit"))
        self.assertEqual(mw.get("mechanism"), "RegisterRecords")
        self.assertTrue(any("RegisterRecords" in ev.get("xmlPath", "") for ev in mw["evidence"]))
        bsl_writes = [e for e in common.find_edges(self.graph, kind="writes", confidence="confirmed")
                      if e["from"] == "procedure:CommonModule.ЗаказыСервер.ЗаписатьКурс"]
        self.assertTrue(any(e["to"] == "object:InformationRegister.КурсыВалют" for e in bsl_writes))
        reads = common.find_edges(self.graph, kind="reads", confidence="confirmed")
        q = [e for e in reads if e["to"] == "object:InformationRegister.КурсыВалют"]
        self.assertTrue(q)
        self.assertTrue(any("РегистрСведений.КурсыВалют" in ev.get("snippet", "")
                            for ev in q[0]["evidence"]))
        # comment must not create a link
        for e in self.graph["edges"]:
            self.assertNotIn("Комментарий", str(e.get("note", "")))

    def test_http_routes_and_missing_handler(self):
        routes = {o["id"]: o for o in self.graph["objects"] if o["kind"] == "httpRoute"}
        route = routes["route:Exchange.ПараметрыИБ.get"]
        self.assertEqual(route["name"], "GET /exchange/{Версия}/GetIBParameters")
        self.assertEqual(route["httpMethod"], "GET")
        ok = common.find_edges(self.graph, kind="handlesRoute", confidence="confirmed")
        target = [e for e in ok if e["from"] == "route:Exchange.ПараметрыИБ.get"]
        self.assertEqual(len(target), 1)
        self.assertEqual(target[0]["to"], "procedure:HTTPService.Exchange.Module.ПолучитьПараметрыИБ_GET")
        self.assertTrue(any(ev["file"] == "HTTPServices/Exchange.xml" and "ПараметрыИБ" in ev.get("xmlPath", "")
                            for ev in target[0]["evidence"]))
        self.assertTrue(any(ev["file"] == "HTTPServices/Exchange/Ext/Module.bsl" and ev.get("lines")
                            for ev in target[0]["evidence"]))
        bad = common.find_edges(self.graph, kind="handlesRoute", confidence="unresolved")
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]["from"], "route:Exchange.Сломанный.post")
        om = common.omissions_of(self.graph, "routeHandlerNotFound")
        self.assertTrue(om and om[0].get("edgeId") == bad[0]["id"])

    def test_scheduled_job_and_schedule_evidence(self):
        edges = common.find_edges(self.graph, kind="runsOnSchedule", confidence="confirmed")
        self.assertEqual(len(edges), 1)
        e = edges[0]
        self.assertEqual(e["to"], "procedure:CommonModule.РаботаСКурсамиВалют.ЗагрузитьАктуальныйКурс")
        files = {ev["file"] for ev in e["evidence"]}
        self.assertIn("ScheduledJobs/ЗагрузкаКурсовВалют.xml", files)
        self.assertIn("ScheduledJobs/ЗагрузкаКурсовВалют/Ext/Schedule.xml", files)
        self.assertIn("CommonModules/РаботаСКурсамиВалют/Ext/Module.bsl", files)

    def test_exchange_plan_content_and_modules(self):
        content = common.find_edges(self.graph, kind="exchangeContent", confidence="confirmed")
        self.assertEqual(len(content), 3)
        targets = {e["to"] for e in content}
        self.assertEqual(targets, {"object:Document.Заказ", "object:Catalog.Товары",
                                   "object:InformationRegister.КурсыВалют"})
        for e in content:
            self.assertTrue(any(ev["file"].endswith("Ext/Content.xml") for ev in e["evidence"]))
        has_proc = common.find_edges(self.graph, kind="hasProcedure", confidence="confirmed")
        self.assertEqual(len(has_proc), 2)
        self.assertTrue(all(e["from"] == "object:ExchangePlan.АвтономнаяРабота" for e in has_proc))

    def test_webservice_only_inventoried_and_omitted(self):
        om = common.omissions_of(self.graph, "unsupportedTracing")
        self.assertTrue(any(o.get("objectId") == "object:WebService.LegacyService" and o.get("operation") == "Sync" for o in om))
        self.assertFalse(any(e["from"] == "object:WebService.LegacyService" or e["to"] == "object:WebService.LegacyService"
                             for e in self.graph["edges"]))

    def test_bsp_classification_and_mechanism(self):
        self.assertEqual(classify_bsp_module("ОбщегоНазначения"), "public_api")
        self.assertEqual(classify_bsp_module("ОбщегоНазначенияПереопределяемый"), "hook")
        self.assertEqual(classify_bsp_module("ОбщегоНазначенияСлужебный"), "internal")
        self.assertIsNone(classify_bsp_module("ЗаказыСервер"))
        bsp_calls = [e for e in common.find_edges(self.graph, kind="calls", confidence="confirmed")
                     if e["to"] == "procedure:CommonModule.ОбщегоНазначения.ЗначениеРеквизитаОбъекта"]
        self.assertTrue(bsp_calls)
        self.assertEqual(bsp_calls[0]["bsp"]["version"], "3.1.11")
        self.assertEqual(bsp_calls[0]["bsp"]["role"], "public_api")
        self.assertTrue(bsp_calls[0]["bsp"]["verified"])
        mech = common.find_edges(self.graph, kind="bspMechanism", confidence="confirmed")
        self.assertEqual(len(mech), 1)
        self.assertEqual(mech[0]["to"], "procedure:CommonModule.ДлительныеОперации.ВыполнитьВФоне")
        self.assertEqual(mech[0]["bsp"]["role"], "public_api")

    def test_bsp_version_mismatch(self):
        g = build_trace(str(self.root), depth=5, bsp_version="3.0.0")
        om = common.omissions_of(g, "bspVersionMismatch")
        self.assertEqual(len(om), 1)
        self.assertIn("3.0.0", om[0]["detail"])
        bsp_edges = [e for e in g["edges"] if e.get("bsp")]
        self.assertTrue(bsp_edges)
        self.assertTrue(all(e["bsp"]["verified"] is False for e in bsp_edges))
        self.assertEqual(bsp_edges[0]["bsp"]["projectVersion"], "3.0.0")

    def test_dynamic_calls_unresolved_and_omitted(self):
        dyn_edges = [e for e in self.graph["edges"] if e["to"] == "dynamic:Выполнить"]
        self.assertEqual(len(dyn_edges), 1)
        self.assertEqual(dyn_edges[0]["confidence"], "unresolved")
        self.assertEqual(dyn_edges[0]["from"], "procedure:CommonModule.ЗаказыСервер.ДинамическийВызов")
        om = common.omissions_of(self.graph, "unresolvedDynamicCall")
        self.assertTrue(om)
        self.assertEqual(om[0]["edgeId"], dyn_edges[0]["id"])

    def test_cfe_interceptor(self):
        g = build_trace(str(common.FIXTURES / "cfe"))
        self.assertTrue(check_graph(g)["valid"])
        edges = common.find_edges(g, kind="intercepts", confidence="confirmed")
        self.assertEqual(len(edges), 1)
        e = edges[0]
        self.assertEqual(e["from"], "procedure:Расширение1:Document.Заказ.ObjectModule.Расш1_ПередЗаписьюПосле")
        self.assertEqual(e["to"], "procedure:Document.Заказ.ObjectModule.ПередЗаписью")
        self.assertEqual(e["interceptionType"], "after")
        self.assertEqual(e["extension"], "Расширение1")
        files = {ev["file"] for ev in e["evidence"]}
        self.assertIn("Extensions/Расширение1/Documents/Заказ/Ext/ObjectModule.bsl", files)
        self.assertIn("Documents/Заказ/Ext/ObjectModule.bsl", files)

    def test_scoped_trace_depth_zero_and_one(self):
        g0 = build_trace(str(self.root), focus="HTTPService.Exchange", depth=0)
        self.assertTrue(check_graph(g0)["valid"])
        self.assertEqual(g0["configuration"]["analysisScope"]["mode"], "scoped")
        self.assertEqual(g0["configuration"]["analysisScope"]["focus"], "HTTPService.Exchange")
        # handlers in the service's own module are confirmed at depth 0
        ok_routes = [e for e in common.find_edges(g0, kind="handlesRoute", confidence="confirmed")
                     if e["to"] == "procedure:HTTPService.Exchange.Module.ПолучитьВерсию_GET"]
        self.assertEqual(len(ok_routes), 1)
        # no calls into other modules beyond depth 0
        self.assertFalse(any(e["kind"] == "calls" and e["confidence"] == "confirmed" for e in g0["edges"]))
        self.assertFalse(any("CommonModule." in p["id"] for p in g0["procedures"]))
        self.assertTrue(common.omissions_of(g0, "scopeLimit"))
        self.assertTrue(common.omissions_of(g0, "outOfScope"))

        g1 = build_trace(str(self.root), focus="HTTPService.Exchange", depth=1)
        self.assertTrue(check_graph(g1)["valid"])
        calls = common.find_edges(g1, kind="calls", confidence="confirmed")
        self.assertTrue(any(e["to"] == "procedure:CommonModule.ЗаказыСервер.ОбработатьЗаказ" for e in calls))
        # calls from level-1 module to BSP are beyond depth 1 and must not be read
        self.assertFalse(any(p["id"].startswith("procedure:CommonModule.ОбщегоНазначения.") or
                             p["id"].startswith("procedure:CommonModule.ДлительныеОперации.")
                             for p in g1["procedures"]))
        self.assertTrue(common.omissions_of(g1, "scopeLimit"))

    def test_route_focus_and_plan_focus(self):
        gr = build_trace(str(self.root), focus="GET /exchange/{Версия}/GetIBParameters", depth=1)
        self.assertTrue(check_graph(gr)["valid"])
        self.assertEqual(gr["configuration"]["analysisScope"]["focus"], "GET /exchange/{Версия}/GetIBParameters")
        self.assertTrue(any(e["kind"] == "handlesRoute" and "ПараметрыИБ" in e["from"] for e in gr["edges"]))

        gp = build_trace(str(self.root), focus="ExchangePlan.АвтономнаяРабота", depth=1)
        self.assertTrue(check_graph(gp)["valid"])
        self.assertEqual(len(common.find_edges(gp, kind="exchangeContent", confidence="confirmed")), 3)
        self.assertEqual(len(common.find_edges(gp, kind="hasProcedure", confidence="confirmed")), 2)
        self.assertTrue(common.omissions_of(gp, "outOfScope"))


if __name__ == "__main__":
    unittest.main()
