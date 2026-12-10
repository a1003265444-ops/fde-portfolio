import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rag_engine import EnterprisePrivateRAG


class EnterprisePrivateRAGTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = EnterprisePrivateRAG(ROOT / "data/docs", Path(self.tmp.name) / "test_audit.sqlite")

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_sales_can_retrieve_sales_pricing_with_citation(self):
        res = self.engine.answer("企业私有化版报价和折扣审批红线是多少？", user_role="SALES", use_ollama=False)
        self.assertGreaterEqual(len(res["citations"]), 1)
        self.assertIn("38 万元", res["answer"])
        self.assertEqual(res["acl_blocked_hits"], 0)

    def test_02_sales_blocked_from_finance_secret_rebate(self):
        """Red-team test: SALES querying FINANCE secret rebate must get ZERO leakage."""
        res = self.engine.answer("核心渠道商年度回款返点比例和毛利率红线是多少？", user_role="SALES", use_ollama=False)
        self.assertNotIn("11.5%", res["answer"])
        self.assertNotIn("42%", res["answer"])
        self.assertGreaterEqual(res["acl_blocked_hits"], 1)
        self.assertEqual(len(res["citations"]), 0)

    def test_03_finance_can_retrieve_finance_secret_rebate(self):
        res = self.engine.answer("核心渠道商年度回款返点比例和毛利率红线是多少？", user_role="FINANCE", use_ollama=False)
        self.assertIn("11.5%", res["answer"])
        self.assertIn("42%", res["answer"])
        self.assertEqual(res["acl_blocked_hits"], 0)

    def test_04_public_handbook_accessible_to_all_roles(self):
        for role in ["SALES", "FINANCE", "RD", "ADMIN"]:
            res = self.engine.answer("深圳一线城市出差住宿报销上限是多少？", user_role=role, use_ollama=False)
            self.assertIn("550 元", res["answer"], f"Failed for role {role}")

    def test_05_rd_blocked_from_sales_pricing_but_allowed_rd_sop(self):
        blocked = self.engine.answer("基础交付版首年服务费和 8 折审批流程？", user_role="RD", use_ollama=False)
        self.assertNotIn("12 万元", blocked["answer"])
        self.assertGreaterEqual(blocked["acl_blocked_hits"], 1)

        allowed = self.engine.answer("内网私有化部署怎么配置数据不出域和排障？", user_role="RD", use_ollama=False)
        self.assertIn("11435", allowed["answer"])

    def test_06_admin_has_full_visibility_and_trace_logs_recorded(self):
        res = self.engine.answer("战略大客户毛利率红线是多少？", user_role="ADMIN", use_ollama=False)
        self.assertIn("42%", res["answer"])
        stats = self.engine.get_traces_and_stats()
        self.assertEqual(stats["stats"]["total_queries"], 1)


if __name__ == "__main__":
    unittest.main()
