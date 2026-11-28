"""突发事件批量封闭与复查解除的确定性测试。

覆盖真实场景：一笔坠物事件同时影响 BOOT-A01 与 BOOT-A02，A02 另有一笔
电气事故；只收到 A01 的复查报告时，两个展位会得到不同的复查结论。

约束点：
1. 同一事件重复提交不会多封一次；
2. 解除一笔事件不会撤掉另一笔仍有效的限制；
3. 复查班组只能办理自己领到的点位；
4. 按展位分别查看还能办什么复查、能不能进场；
5. 补上 A02 的坠物报告后，只解除坠物限制，电气事故限制仍在。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import incident_control as control
from app.services import exhibition
from app.store import store

A01 = "BOOT-A01"
A02 = "BOOT-A02"
FALLING = 2       # 坠物：A01 + A02，处置班组 结构搭建组
ELECTRICAL = 3    # 电气事故：A02，处置班组 电气检修组
TEAM_STRUCT = "结构搭建组"
TEAM_ELEC = "电气检修组"


def _reset_control_state():
    """清空控制表并还原两条事件的状态，让每个用例互不影响。"""
    store.incident_closures.clear()
    store.recheck_permits.clear()
    store.recheck_reports.clear()
    store._control_id_counters.update({
        "incident_closure": 0,
        "recheck_permit": 0,
        "recheck_report": 0,
    })
    for incident_id in (FALLING, ELECTRICAL):
        incident = store.find("incident", incident_id)
        if incident is not None:
            incident["status"] = "待确认"
            incident["pending"] = True
            incident["abnormal"] = True


class TestLocationScope(unittest.TestCase):
    def test_multi_booth_location_resolves_both(self):
        """发生位置同时写到两个展位时应解析出两个受影响展位。"""
        self.assertEqual(control.affected_booths("BOOT-A01、BOOT-A02"), [A01, A02])

    def test_single_booth_with_suffix(self):
        self.assertEqual(control.affected_booths("BOOT-A02内部"), [A02])

    def test_area_location_has_no_booth(self):
        self.assertEqual(control.affected_booths("主通道"), [])

    def test_shorthand_booth_reference(self):
        self.assertEqual(control.affected_booths("A02 展位"), [A02])
        self.assertEqual(control.affected_booths("B01入口"), ["BOOT-B01"])


class TestBatchClose(unittest.TestCase):
    def setUp(self):
        _reset_control_state()

    def test_one_incident_closes_all_affected_booths(self):
        """一笔坠物事件应同时封闭 A01 和 A02，并各开一张复查许可。"""
        result = control.batch_close_incidents([FALLING])
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(sorted(result["affected_booths"]), [A01, A02])
        self.assertEqual(len(result["opened"]), 2)
        for item in result["opened"]:
            self.assertEqual(item["status"], control.CLOSURE_OPEN)
            self.assertEqual(item["permit_status"], control.PERMIT_PENDING)
            self.assertEqual(item["team"], TEAM_STRUCT)
        self.assertEqual(sorted(c["booth_no"] for c in control.active_closures(A01)), [A01])
        self.assertEqual(len(control.active_closures(A02)), 1)

    def test_duplicate_submission_does_not_close_twice(self):
        """同一事件重复提交不能多封一次。"""
        first = control.batch_close_incidents([FALLING])
        second = control.batch_close_incidents([FALLING])
        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])
        self.assertEqual(second["opened"], [])
        self.assertEqual(len(second["already_closed"]), 2)
        self.assertEqual(len(store.incident_closures), 2)
        self.assertEqual(len(store.recheck_permits), 2)
        self.assertIn("未重复封闭", second["reason"])

    def test_duplicate_ids_in_one_request_are_deduped(self):
        """同一次请求里重复 id 只按一个事件处理。"""
        result = control.batch_close_incidents([FALLING, FALLING, FALLING])
        self.assertEqual(len(result["opened"]), 2)
        self.assertEqual(len(store.incident_closures), 2)

    def test_unknown_incident_reported(self):
        result = control.batch_close_incidents([999])
        self.assertFalse(result["ok"])
        self.assertEqual(result["unknown_incident_ids"], [999])


class TestRecheckPermissionAndRelease(unittest.TestCase):
    def setUp(self):
        _reset_control_state()
        control.batch_close_incidents([FALLING])
        control.batch_close_incidents([ELECTRICAL])

    def _permit(self, incident_id, booth_no):
        permit = control.find_permit_for(incident_id, booth_no)
        self.assertIsNotNone(permit, f"事件{incident_id}@{booth_no} 应有待办复查许可")
        return permit

    def test_only_assigned_team_can_report(self):
        """复查班组只能办自己领到的点位。"""
        permit = self._permit(ELECTRICAL, A02)
        denied = control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="越权代签")
        self.assertFalse(denied["ok"])
        self.assertIn("无权办理", denied["reason"])
        # 许可未被消耗，原班组仍可办理
        self.assertEqual(control.find_permit(permit["id"])["status"], control.PERMIT_PENDING)

    def test_a01_report_does_not_release_a02(self):
        """只收到 A01 的报告时，A02 的坠物封闭仍然有效。"""
        permit_a01 = self._permit(FALLING, A01)
        result = control.submit_recheck_report(
            permit_a01["id"], team=TEAM_STRUCT, conclusion="合格",
            summary="A01 顶部复查合格")
        self.assertTrue(result["ok"], result["reason"])
        self.assertTrue(result["lifted"])
        self.assertEqual(control.active_closures(A01), [])
        self.assertEqual(len(control.active_closures(A02)), 2)

    def test_reports_follow_their_own_event(self):
        """A01 报告合格、A02 坠物报告不合格，两展位结论不同。"""
        permit_a01 = self._permit(FALLING, A01)
        permit_a02 = self._permit(FALLING, A02)
        control.submit_recheck_report(
            permit_a01["id"], team=TEAM_STRUCT, conclusion="合格", summary="A01 合格")
        failed = control.submit_recheck_report(
            permit_a02["id"], team=TEAM_STRUCT, conclusion="不合格", summary="A02 仍有碎屑")
        self.assertTrue(failed["ok"], failed["reason"])
        self.assertFalse(failed["lifted"])
        # 不合格会重新开具下一轮复查许可，限制继续保持
        self.assertIsNotNone(failed["follow_up_permit"])
        self.assertEqual(len(control.active_closures(A02)), 2)

    def test_lifting_falling_keeps_electrical_restriction(self):
        """解除坠物那笔不能撤掉 A02 的电气事故限制。"""
        for incident_id in (FALLING, ELECTRICAL):
            permit = self._permit(incident_id, A02)
            team = TEAM_STRUCT if incident_id == FALLING else TEAM_ELEC
            result = control.submit_recheck_report(
                permit["id"], team=team, conclusion="合格",
                summary=f"事件{incident_id}复查合格")
            self.assertTrue(result["lifted"], result["reason"])

            active = control.active_closures(A02)
            if incident_id == FALLING:
                self.assertEqual([c["incident_id"] for c in active], [ELECTRICAL])
                self.assertFalse(result["booth"]["entry"]["allowed"])
            else:
                self.assertEqual(active, [])
                self.assertTrue(result["booth"]["entry"]["allowed"])

    def test_duplicate_report_number_is_idempotent(self):
        """同一报告编号重复提交不重复生成、不重复解除。"""
        permit = self._permit(FALLING, A01)
        first = control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格",
            summary="A01 合格", report_no="RR-A01-1")
        second = control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格",
            summary="A01 合格", report_no="RR-A01-1")
        self.assertTrue(first["ok"])
        self.assertTrue(second.get("duplicate"))
        self.assertEqual(len(store.recheck_reports), 1)

    def test_report_after_closure_lifted_rejected(self):
        permit = self._permit(FALLING, A01)
        control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="A01 合格")
        again = control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="再次提交")
        self.assertFalse(again["ok"])
        self.assertEqual(len(store.recheck_reports), 1)

    def test_resubmitting_lifted_incident_does_not_reclose(self):
        """A01 限制解除后再次批量提交：A01 不重封，A02 仍处于封闭中。"""
        permit = self._permit(FALLING, A01)
        control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="A01 合格")
        again = control.batch_close_incidents([FALLING])
        self.assertTrue(again["ok"])
        self.assertEqual(again["opened"], [])
        self.assertEqual(len(again["already_lifted"]), 1)
        self.assertEqual(len(again["already_closed"]), 1)
        self.assertEqual(control.active_closures(A01), [])
        self.assertEqual(len(control.active_closures(A02)), 2)  # 坠物 + 电气都还在


class TestBoothStatusView(unittest.TestCase):
    def setUp(self):
        _reset_control_state()
        control.batch_close_incidents([FALLING])
        control.batch_close_incidents([ELECTRICAL])

    def test_booth_views_differ(self):
        """分别查看两个展位：A01 可办 1 项复查，A02 可办 2 项，且都不能进场。"""
        a01 = control.booth_status(A01)
        a02 = control.booth_status(A02)
        self.assertTrue(a01["ok"])
        self.assertEqual(a01["active_closure_count"], 1)
        self.assertEqual(len(a01["recheck_actions"]), 1)
        self.assertFalse(a01["entry"]["allowed"])

        self.assertEqual(a02["active_closure_count"], 2)
        self.assertEqual(sorted(r["incident_type"] for r in a02["restrictions"]),
                         ["安全事故", "设施故障"])
        self.assertEqual(len(a02["recheck_actions"]), 2)
        self.assertFalse(a02["entry"]["allowed"])

    def test_entry_allowed_after_all_released(self):
        for incident_id, team in ((FALLING, TEAM_STRUCT), (ELECTRICAL, TEAM_ELEC)):
            permit = control.find_permit_for(incident_id, A02)
            control.submit_recheck_report(
                permit["id"], team=team, conclusion="合格", summary="复查合格")
        a02 = control.booth_status(A02)
        self.assertTrue(a02["entry"]["allowed"])
        self.assertEqual(a02["active_closure_count"], 0)
        self.assertEqual(a02["recheck_actions"], [])


class TestSafetyPermitView(unittest.TestCase):
    def setUp(self):
        _reset_control_state()
        control.batch_close_incidents([FALLING, ELECTRICAL])

    def test_safety_view_scoped_to_booth_and_team(self):
        """巡检台按展位打开许可：A01 只有坠物点位，A02 有坠物和电气两个。"""
        a01 = control.safety_permit_view(booth_no=A01)
        self.assertEqual(len(a01), 1)
        self.assertEqual(a01[0]["incident_id"], FALLING)
        self.assertEqual(a01[0]["event_location"], "BOOT-A01、BOOT-A02")

        a02 = control.safety_permit_view(booth_no=A02)
        self.assertEqual(sorted(p["incident_type"] for p in a02), ["安全事故", "设施故障"])

        elec_only = control.safety_permit_view(team=TEAM_ELEC)
        self.assertEqual([(p["booth_no"], p["incident_id"]) for p in elec_only], [(A02, ELECTRICAL)])

    def test_safety_view_shows_other_open_restrictions(self):
        """A02 的坠物许可上要能看到同展位还有电气限制未解除。"""
        a02 = control.safety_permit_view(booth_no=A02)
        falling = next(p for p in a02 if p["incident_id"] == FALLING)
        self.assertEqual(falling["other_open_closures"],
                         [{"incident_id": ELECTRICAL, "incident_type": "设施故障"}])


class TestDownstreamGates(unittest.TestCase):
    def setUp(self):
        _reset_control_state()

    def test_closure_blocks_checklist_signoff_and_handover(self):
        """封闭期间 A01 的验收项不能签收、交场被拒。"""
        control.batch_close_incidents([FALLING])
        signoff = exhibition.validate_checklist_signoff(1)
        self.assertFalse(signoff["ok"])
        self.assertIn("封闭", signoff["reason"])
        handover = exhibition.validate_handover(1)
        self.assertFalse(handover["ok"])
        self.assertIn("封闭", handover["reason"])

    def test_lifting_restores_checklist_signoff(self):
        control.batch_close_incidents([FALLING])
        permit = control.find_permit_for(FALLING, A01)
        control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="A01 合格")
        # A01 巡检本身已确认，解除后签收门禁恢复
        self.assertTrue(exhibition.validate_checklist_signoff(1)["ok"])

    def test_incident_cannot_be_confirmed_while_closed(self):
        """限制未解除时事件不能提前确认处置。"""
        from app.services import service_for
        control.batch_close_incidents([FALLING])
        svc = service_for("incident")
        allowed, reason = svc.validate_action(FALLING, "确认处置")
        self.assertFalse(allowed)
        self.assertIn("封闭", reason)

        permit = control.find_permit_for(FALLING, A01)
        control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="A01 合格")
        # A02 仍封闭，事件仍不能确认
        allowed, _ = svc.validate_action(FALLING, "确认处置")
        self.assertFalse(allowed)

        permit = control.find_permit_for(FALLING, A02)
        control.submit_recheck_report(
            permit["id"], team=TEAM_STRUCT, conclusion="合格", summary="A02 合格")
        allowed, reason = svc.validate_action(FALLING, "确认处置")
        self.assertTrue(allowed, reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)
