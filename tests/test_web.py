"""HTTP contract and privacy boundaries. Optional extra: pip install '.[web]'."""
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if find_spec("fastapi"):
    from fastapi.testclient import TestClient
    from zhiyu_finance.web import create_app


@unittest.skipUnless(find_spec("fastapi"), "需要可选的 web 依赖")
class WebTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(create_app("demo"), base_url="http://localhost"))

    def ask(self, question):
        resp = self.client.post("/api/ask", json={"question": question})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        return resp.json()

    def test_offline_assets(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("知域金融", page.text)
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        for file in ["app.js", "ui.js", "answer.js", "mark.svg", "style.css"]:
            self.assertEqual(self.client.get("/assets/" + file).status_code, 200)
        self.assertEqual(self.client.get("/assets/%2E%2E/web.py").status_code, 404)

    def test_demo_is_disposable_and_independent_of_global_source(self):
        self.assertEqual(self.client.get("/healthz").json(), {"status": "ok"})
        status = self.client.get("/api/status").json()
        self.assertTrue(status["synthetic"])
        self.assertEqual(status["articles"], 13)
        self.assertEqual(len(status["dates"]), 3)
        self.assertIn("/api/ask", self.client.get("/openapi.json").json()["paths"])
        with TestClient(create_app("demo"), base_url="http://localhost") as client:
            path = client.app.state.service.rag.source
            self.assertTrue(path.exists())
        self.assertFalse(path.exists())

    def test_structured_answers_and_sanitized_evidence(self):
        result = self.ask("美油和布油的收盘价与涨跌幅是多少？")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(len(result["facts"]), 4)
        self.assertEqual(len(result["sources"]), 2)
        for f in result["facts"]:
            source = result["sources"][f["ref"] - 1]
            self.assertNotIn("source_url", source)
            self.assertEqual(f["source_id"], source["source_id"])
            self.assertIn(f["quote"], source["text"])

    def test_release_arithmetic_keeps_original_values_and_evidence(self):
        question = "美国11月CPI同比市场预期比前值差多少个基点？"
        result = self.ask(question)
        self.assertEqual((result["route"], result["status"]), ("release", "sourced"))
        self.assertEqual(result["comparisons"], [{
            "left_field": "市场预期", "left_value": "3.20%", "right_field": "前值",
            "right_value": "3.00%", "difference": "20", "unit": "基点", "ref": 1,
        }])
        self.assertEqual(result["sources"][0]["ref"], 1)
        self.assertIn("预期3.20%，前值3.00%", result["sources"][0]["text"])
        refused = self.ask(question + "请采用修正后前值。")
        self.assertEqual(refused["status"], "refused")
        self.assertEqual(refused["comparisons"], [])

    def test_cpi_has_only_observed_endpoints_and_marks_missing_market(self):
        result = self.ask("2026年11月美国CPI公布后30分钟，现货黄金、美元指数和纳指期货怎么走？")
        self.assertEqual(result["status"], "partial")
        gold, dxy, nq = result["review"]["movements"]
        self.assertEqual((gold["before"], gold["after"], gold["change_pct"]), ("4180.00", "4200.90", "+0.50"))
        self.assertEqual(dxy["change_pct"], "-0.30")
        self.assertTrue(nq["missing"])
        self.assertIsNone(nq["change_pct"])
        self.assertEqual(result["sources"][0]["ref"], 1)

    def test_categories(self):
        self.assertEqual(self.ask("布伦特原油最低价是多少？")["status"], "refused")
        self.assertEqual(self.ask("贵金属最近行情怎么样")["status"], "partial")
        self.assertEqual(self.ask("美国11月CPI同比实际值比预期差多少")["status"], "sourced")

    def test_validation_never_echoes_input_or_accepts_server_overrides(self):
        for body in [{"question": " "}, {"question": "x" * 513}, {"question": "private", "source": "/tmp/a"}]:
            resp = self.client.post("/api/ask", json=body)
            self.assertEqual(resp.status_code, 422)
            self.assertNotIn("private", resp.text)
        self.assertEqual(self.client.get("/api/status", headers={"Host": "attacker.invalid"}).status_code, 400)

    def test_stream_protocol_and_backend_error(self):
        body = {"question": "WTI收盘价"}
        resp = self.client.post("/api/ask/stream", json=body)
        self.assertIn("text/event-stream", resp.headers["content-type"])
        progress, result = resp.text.strip().split("\n\n")
        self.assertIn("event: progress", progress)
        self.assertTrue(result.startswith("event: result"))
        self.assertEqual(json.loads(result.split("data: ")[1])["status"], "verified")
        with patch.object(self.client.app.state.service, "ask", side_effect=OSError("/secret")):
            resp = self.client.post("/api/ask/stream", json=body)
            self.assertIn("event: error", resp.text)
            self.assertNotIn("/secret", resp.text)
            self.assertEqual(self.client.post("/api/ask", json=body).status_code, 503)

    def test_missing_database_is_unhealthy_without_path_disclosure(self):
        with TemporaryDirectory() as tmp:
            with TestClient(create_app("snapshot", Path(tmp) / "private.db"), base_url="http://localhost") as client:
                resp = client.get("/healthz")
                self.assertEqual(resp.status_code, 503)
                self.assertNotIn(tmp, resp.text)
