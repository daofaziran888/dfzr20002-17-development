"""安全巡检领域服务：巡检状态联动验收清单签收和交场门禁。

突发事件封闭后，复查许可挂在被影响展位下、由事件的处置班组办理。
本服务负责把许可呈现给巡检台，并接收复查报告后驱动限制解除。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import incident_control
from app.store import store


class SafetyService(BaseModuleService):
    MODULE = "safety"
    ENTITY = "巡检记录"
    OPERATION_TERM = "关闭隐患"
    LIST_FIELDS = ["检查点位", "隐患等级", "整改措施", "复查日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["检查点位", "隐患等级", "整改措施"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"关闭隐患": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
    RELATED_MODULES = ["checklist", "handover", "incident"]

    def validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        level = str(values.get("隐患等级", "")).strip()
        if level not in ("轻微", "一般", "严重", "重大"):
            errors.append(f"隐患等级 {level} 不在允许范围（轻微/一般/严重/重大）")
        return errors

    def validate_action(self, entry_id: int, action: str) -> tuple[bool, str]:
        if action == "关闭隐患":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return False, "巡检记录不存在"
            # 展位仍有未解除的突发事件限制时，隐患不能直接关闭
            booth_no = str(entry.get("检查点位", ""))
            gate = incident_control.entry_gate(booth_no)
            if not gate["allowed"]:
                return False, gate["reason"]
        return True, ""

    # ---------- 事件复查许可 ----------

    def recheck_permits(
        self,
        *,
        booth_no: str | None = None,
        team: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """巡检台看到的复查许可：与事件关联，按受影响展位和班组筛选。"""
        if status and status != incident_control.PERMIT_PENDING:
            return incident_control.list_permits(
                booth_no=booth_no, team=team, status=status)
        return incident_control.safety_permit_view(booth_no=booth_no, team=team)

    def submit_recheck_report(
        self,
        permit_id: int,
        *,
        team: str,
        conclusion: str,
        summary: str,
        report_no: str = "",
    ) -> dict[str, Any]:
        """登记复查报告。许可办结后，合格报告只解除对应的这一笔封闭。"""
        return incident_control.submit_recheck_report(
            permit_id,
            team=team,
            conclusion=conclusion,
            summary=summary,
            report_no=report_no,
        )

    def booth_recheck_view(self, booth_no: str) -> dict[str, Any]:
        """单个展位的复查 / 进场结论。"""
        return incident_control.booth_status(booth_no)

    def domain_snapshot(self) -> dict[str, Any]:
        base = super().domain_snapshot()
        rows = store.rows(self.MODULE)
        by_level: dict[str, int] = {}
        for row in rows:
            level = str(row.get("隐患等级", "未分类"))
            by_level[level] = by_level.get(level, 0) + 1
        base["by_danger_level"] = by_level
        base["recheck_control"] = incident_control.control_summary()
        return base
