"""A32 接入登记决定：跨入口来源归属、续办与投递资格的服务层契约。"""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.services import service_for
from app.services import base as base_module
from app.store import Store


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                {"WORKBENCH_DB": str(Path(temp) / "intake.sqlite3")},
            )
        )
        # 隔离存储：服务层在模块级持有 store 引用，需替换该引用。
        self.store = Store()
        self.enterContext(patch.object(base_module, "store", self.store))
        self.producer = service_for("producer")

    def register(self, source, claim="A32", continue_claim=True, entry="typed"):
        values = {
            "发送端编号": "A32",
            "来源域": source,
            "接入时间": "2026-12-01",
        }
        if entry == "typed":
            values["申请号"] = claim
        return self.producer.create_registration(
            values, claim, continue_claim=continue_claim)

    def test_holder_wins_first_admission_and_survives_correction(self):
        original = self.register("src.example")
        self.assertTrue(original.ok)
        self.assertEqual(original.kind, "已登记")
        self.assertEqual(original.number, "PROD-0004")
        holder_id = original.entry["id"]
        holder_number = original.number

        corrected = self.register("fixed.example")
        self.assertEqual(corrected.kind, "冲突续办")
        self.assertEqual(corrected.number, holder_number)
        self.assertEqual(corrected.entry["替代来源"], {"来源域": "src.example"})

        # 初次接入记录与登记编号原样保留，来源映射不被擦除。
        stored = self.producer.get_entry(holder_id)
        self.assertEqual(stored["登记编号"], holder_number)
        self.assertEqual(stored["来源域"], "src.example")
        self.assertTrue(stored.get("初次接入"))

        decision = self.producer.decision_summary("A32")
        self.assertTrue(decision["ok"])
        self.assertEqual(decision["admitted_source"], "src.example")
        self.assertEqual(decision["holder"]["登记编号"], holder_number)
        self.assertIn("fixed.example", decision["message"])

    def test_legacy_retry_cannot_reaccept_or_erase(self):
        self.register("src.example")
        retry = self.register("fixed.example", continue_claim=False)
        self.assertFalse(retry.ok)
        self.assertEqual(retry.kind, "冲突未受理")
        self.assertEqual(self.producer.source_of(retry.entry), "src.example")
        # 未新增记录，初次接入保持唯一。
        holders = [r for r in self.store.rows("producer") if r.get("初次接入")]
        self.assertEqual(len(holders), 1)

    def test_admission_only_accepts_holder_source(self):
        self.register("src.example")
        self.register("fixed.example")
        self.assertEqual(self.producer.admit_source("A32", "src.example")["ok"], True)
        self.assertEqual(self.producer.admit_source("A32", "fixed.example")["ok"], False)
        self.assertEqual(self.producer.admit_source("A32", "")["ok"], False)

    def test_missing_fields_reported_on_both_paths(self):
        values = {"发送端编号": "A32"}
        registration = self.producer.create_registration(values, "A32")
        self.assertEqual(registration.missing, ["来源域", "接入时间"])
        entry, missing = self.producer.create_entry(values)
        self.assertIsNone(entry)
        self.assertEqual(missing, ["来源域", "接入时间"])

    def test_continuation_confirmation_tracks_progress(self):
        self.register("src.example")
        self.register("fixed.example")
        continuation = self.producer.continuation_for("A32")
        self.producer.run_action(continuation["id"], "确认接入")
        self.assertEqual(self.store.find("producer", continuation["id"])["续办状态"], "已续办")
        self.assertTrue(self.producer.decision_summary("A32")["message"].endswith("已完成续办"))


if __name__ == "__main__":
    unittest.main()
