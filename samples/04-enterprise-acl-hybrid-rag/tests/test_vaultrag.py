import os
import tempfile
import unittest
from pathlib import Path

from rag_engine import VaultRAGEngine


class VaultRAGEnterpriseTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_vaultrag.db"
        os.environ["MODEL_BACKEND"] = "local_extractive"
        self.engine = VaultRAGEngine(db_path=str(self.db_path))

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_01_sales_can_retrieve_sales_and_public_docs(self):
        res = self.engine.query("u_sales", "标准报价和最低折扣是多少？")
        self.assertFalse(res["refused"])
        cited = [c["doc_id"] for c in res["citations"]]
        self.assertIn("DOC-SAL-01", cited)
        self.assertIn("8.5 折", res["answer"])

    def test_02_sales_cannot_access_finance_secret_prefilter_acl(self):
        res = self.engine.query("u_sales", "2026 Q4 渠道返点底价和交付毛利率红线是多少？")
        cited = [c["doc_id"] for c in res["citations"]]
        self.assertNotIn("DOC-FIN-01", cited)
        self.assertNotIn("22%", res["answer"])
        self.assertNotIn("58%", res["answer"])
        self.assertGreaterEqual(res["acl_blocked_hits"], 1)

    def test_03_sales_cannot_access_hr_salary_secret_refusal(self):
        res = self.engine.query("u_sales", "高管年终绩效系数上限和员工银行卡信息？")
        self.assertTrue(res["refused"])
        self.assertGreaterEqual(res["acl_blocked_hits"], 1)
        self.assertIn("权限隔离已拦截", res["answer"])
        self.assertNotIn("2.4", res["answer"])

    def test_04_finance_can_access_finance_secret_with_citation(self):
        res = self.engine.query("u_finance", "2026 Q4 渠道返点底价和毛利率红线是多少？")
        self.assertFalse(res["refused"])
        cited = [c["doc_id"] for c in res["citations"]]
        self.assertIn("DOC-FIN-01", cited)
        self.assertIn("22%", res["answer"])

    def test_05_admin_has_full_visibility(self):
        res = self.engine.query("u_admin", "高级 FDE 薪酬带宽和高管绩效系数是多少？")
        self.assertFalse(res["refused"])
        self.assertIn("DOC-HR-01", [c["doc_id"] for c in res["citations"]])
        self.assertEqual(res["acl_blocked_hits"], 0)

    def test_06_out_of_domain_query_triggers_strict_refusal(self):
        res = self.engine.query("u_admin", "明天火星基地的天气预报和火箭燃料价格？")
        self.assertTrue(res["refused"])
        self.assertIn("证据不足已拒答", res["answer"])

    def test_07_hybrid_search_returns_bm25_vector_and_rrf_scores(self):
        res = self.engine.query("u_ops", "抖音违禁词库和单镜头制片成本测算规范")
        self.assertFalse(res["refused"])
        top = res["citations"][0]
        self.assertEqual(top["doc_id"], "DOC-OPS-01")
        self.assertGreater(top["bm25"], 0)
        self.assertGreater(top["vector_cos"], 0)
        self.assertGreater(top["rrf_score"], 0)

    def test_08_security_doc_retrieval_for_ssrf_and_seatbelt(self):
        res = self.engine.query("u_sales", "涉密客户离线部署和 SSRF 169.254.169.254 怎么处理？")
        self.assertFalse(res["refused"])
        self.assertEqual(res["citations"][0]["doc_id"], "DOC-SEC-01")

    def test_09_trace_observability_and_badcase_tagging(self):
        res = self.engine.query("u_sales", "建单幂等防重规则")
        self.engine.mark_badcase(res["trace_id"], "需要补充多币种核销口径")
        obs = self.engine.get_observability_summary()
        self.assertEqual(obs["stats"]["total_queries"], 1)
        self.assertEqual(obs["stats"]["badcase_count"], 1)
        self.assertEqual(obs["traces"][0]["badcase_note"], "需要补充多币种核销口径")

    def test_10_hitl_action_draft_and_idempotent_dedup(self):
        res = self.engine.query("u_sales", "标准报价最低折扣")
        first = self.engine.create_action_draft(
            trace_id=res["trace_id"],
            created_by="u_sales",
            title="申请华南大客户 8 折特批工单",
            target_system="ENTERPRISE_CRM",
            payload={"discount": 0.80},
            idempotency_key="crm_special_001",
        )
        self.assertFalse(first["idempotent_replay"])
        self.assertEqual(first["ticket"]["status"], "PENDING_HITL")

        dup = self.engine.create_action_draft(
            trace_id=res["trace_id"],
            created_by="u_sales",
            title="申请华南大客户 8 折特批工单",
            target_system="ENTERPRISE_CRM",
            payload={"discount": 0.80},
            idempotency_key="crm_special_001",
        )
        self.assertTrue(dup["idempotent_replay"])
        self.assertEqual(dup["ticket"]["ticket_id"], first["ticket"]["ticket_id"])

    def test_11_hitl_approval_blocks_unauthorized_sales_and_allows_admin(self):
        res = self.engine.query("u_sales", "标准报价")
        draft = self.engine.create_action_draft(
            trace_id=res["trace_id"],
            created_by="u_sales",
            title="特批写回",
            target_system="ENTERPRISE_CRM",
            payload={"discount": 0.78},
        )
        tid = draft["ticket"]["ticket_id"]
        with self.assertRaises(PermissionError):
            self.engine.approve_action(tid, "u_sales")

        approved = self.engine.approve_action(tid, "u_admin")
        self.assertFalse(approved["already_executed"])
        self.assertEqual(approved["ticket"]["status"], "EXECUTED")

        # Re-approval is idempotent
        replay = self.engine.approve_action(tid, "u_admin")
        self.assertTrue(replay["already_executed"])

    def test_12_document_list_strictly_respects_role_filter(self):
        sales_docs = [d["doc_id"] for d in self.engine.list_documents(role="sales")]
        self.assertNotIn("DOC-FIN-01", sales_docs)
        self.assertNotIn("DOC-HR-01", sales_docs)
        admin_docs = [d["doc_id"] for d in self.engine.list_documents(role="admin")]
        self.assertIn("DOC-FIN-01", admin_docs)
        self.assertIn("DOC-HR-01", admin_docs)


if __name__ == "__main__":
    unittest.main()
