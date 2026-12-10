import unittest
from schema_qa import AgendaSlot, ViewConfig, validate_agenda_zero_overlap, validate_orphan_tasks, validate_frontline_cognitive_load


class SchemaQATest(unittest.TestCase):
    def test_zero_overlap_pass(self):
        slots = [
            AgendaSlot("S01", "签到入场", 0, 30, "会务组"),
            AgendaSlot("S02", "开幕致辞", 30, 50, "嘉宾组"),
            AgendaSlot("S03", "主题演讲", 50, 110, "内容组"),
        ]
        self.assertEqual(validate_agenda_zero_overlap(slots), [])

    def test_overlap_detected(self):
        slots = [
            AgendaSlot("S01", "圆桌论坛", 100, 150, "内容组"),
            AgendaSlot("S02", "茶歇交流", 140, 170, "会务组"),
        ]
        errs = validate_agenda_zero_overlap(slots)
        self.assertEqual(len(errs), 1)
        self.assertIn("OVERLAP:S01", errs[0])

    def test_orphan_task_group_detected(self):
        errs = validate_orphan_tasks(
            [{"task_id": "T01", "group": "会务组"}, {"task_id": "T02", "group": "未注册组"}],
            {"会务组", "嘉宾组"},
        )
        self.assertEqual(errs, ["ORPHAN_GROUP:T02:未注册组"])

    def test_v2_frontline_view_load_guardrail(self):
        v1_overloaded = ViewConfig("V1_一线全量填报", "frontline", [f"col_{i}" for i in range(33)], max_frontline_cols=8)
        v2_refactored = ViewConfig("V2_一线精简视图", "frontline", ["任务名", "状态", "负责人", "截止时间", "阻塞备注"], max_frontline_cols=8)
        self.assertEqual(len(validate_frontline_cognitive_load([v1_overloaded])), 1)
        self.assertEqual(validate_frontline_cognitive_load([v2_refactored]), [])


if __name__ == "__main__":
    unittest.main()
