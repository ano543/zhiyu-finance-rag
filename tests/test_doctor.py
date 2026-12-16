import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import unittest
from unittest.mock import patch

from zhiyu_finance import config, doctor
from zhiyu_finance.finance_rag import EmptyCorpusError, FinanceRag
from zhiyu_finance.snapshot import temporary_demo


class DoctorTests(unittest.TestCase):
    def test_demo_has_no_external_requirements_or_secret_output(self):
        stream = io.StringIO()
        with (patch.dict(os.environ, {"JIN10_MCP_TOKEN": "blocked-test-value", "ZHIYU_CPI_LIVE": "1"}),
              redirect_stdout(stream), patch("httpx.Client.send", side_effect=AssertionError("outbound request"))):
            self.assertEqual(doctor.main(["--mode", "demo", "--json"]), 0)
        self.assertNotIn("blocked-test-value", stream.getvalue())
        summary = json.loads(stream.getvalue())
        self.assertTrue(summary["ok"])
        self.assertTrue({"database", "answer", "review"} <= {row["item"] for row in summary["checks"]})

    def test_missing_database_and_weights_are_not_created(self):
        with temporary_demo() as demo, patch.object(config, "GEN_DIR", demo.parent / "empty"):
            missing = demo.parent / "missing.db"
            findings = doctor.diagnose("local", False, missing)
            self.assertTrue({"database", "generation"} <= {f["item"] for f in findings if not f["ok"]})
            self.assertFalse(missing.exists())

    def test_endpoint_diagnostics_do_not_contact_or_print_private_address(self):
        settings = {"ZHIYU_CHAT_MODEL": "sensitive", "ZHIYU_CHAT_BASE_URL": "http://localhost:11434/v1"}
        with (temporary_demo() as demo, patch.dict(os.environ, settings),
              patch("httpx.Client.send", side_effect=AssertionError("outbound request"))):
            findings = doctor.diagnose("compatible", False, demo)
            self.assertTrue(all(f["ok"] for f in findings))
            self.assertNotIn("sensitive", repr(findings))
            self.assertNotIn("11434", repr(findings))

    def test_index_cannot_alias_news_even_with_a_hard_link(self):
        with temporary_demo() as demo:
            alias = Path(demo.parent, "other.db")
            alias.hardlink_to(demo)
            before = demo.read_bytes()
            for target in (demo, alias):
                with self.assertRaisesRegex(EmptyCorpusError, "同一文件"):
                    FinanceRag(demo, target).refresh()
            self.assertEqual(demo.read_bytes(), before)
