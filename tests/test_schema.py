import copy
import unittest

import common
from archify1c.indexer import index_configuration
from archify1c.schema import check_graph
from archify1c.tracer import build_trace


class SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = build_trace(str(common.FIXTURES / "base"), depth=5)

    def test_valid_trace_passes(self):
        res = check_graph(self.graph)
        self.assertTrue(res["valid"], res["errors"])
        self.assertGreater(res["stats"]["confirmed"], 0)
        self.assertGreater(res["stats"]["unresolved"], 0)

    def test_confirmed_edge_without_evidence_is_rejected(self):
        g = copy.deepcopy(self.graph)
        target = next(e for e in g["edges"] if e["confidence"] == "confirmed")
        target["evidence"] = []
        res = check_graph(g)
        self.assertFalse(res["valid"])
        self.assertTrue(any(e["code"] == "confirmedWithoutEvidence" for e in res["errors"]))

    def test_unresolved_edge_must_be_in_omissions(self):
        g = copy.deepcopy(self.graph)
        target = next(e for e in g["edges"] if e["confidence"] == "unresolved")
        g["omissions"] = [o for o in g["omissions"] if o.get("edgeId") != target["id"]]
        res = check_graph(g)
        self.assertFalse(res["valid"])
        self.assertTrue(any(e["code"] == "unresolvedNotOmitted" for e in res["errors"]))

    def test_dangling_edge_and_duplicate_ids(self):
        g = copy.deepcopy(self.graph)
        g["edges"][0] = dict(g["edges"][0], to="object:Missing")
        res = check_graph(g)
        self.assertFalse(res["valid"])
        self.assertTrue(any(e["code"] == "danglingEdge" for e in res["errors"]))
        g = copy.deepcopy(self.graph)
        g["objects"].append(dict(g["objects"][0]))
        res = check_graph(g)
        self.assertFalse(res["valid"])
        self.assertTrue(any(e["code"] == "duplicateId" for e in res["errors"]))

    def test_schema_version_and_required_fields(self):
        g = copy.deepcopy(self.graph)
        g["schemaVersion"] = "0.0"
        del g["edges"]
        res = check_graph(g)
        self.assertFalse(res["valid"])
        codes = {e["code"] for e in res["errors"]}
        self.assertIn("schemaVersion", codes)
        self.assertIn("missingField", codes)

    def test_index_graph_is_schema_valid(self):
        g = index_configuration(str(common.FIXTURES / "base"))
        res = check_graph(g)
        self.assertTrue(res["valid"], res["errors"])


if __name__ == "__main__":
    unittest.main()
