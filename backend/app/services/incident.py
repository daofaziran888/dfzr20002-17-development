"""突发事件领域服务：事件等级分类、处置时效跟踪、场馆关联。

事件的封闭与复查闭环放在 incident_control 服务里，本服务在「确认处置」
时校验该事件是否还有未办结的复查许可，避免限制没解除就先把事件关掉。
"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.services import incident_control
from app.store import store


class IncidentService(BaseModuleService):
    MODULE = "incident"
    ENTITY = "事件记录"
    OPERATION_TERM = "确认处置"
    LIST_FIELDS = ["事件类型", "发生位置", "处置班组", "处置结果", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["事件类型", "发生位置", "处置班组", "处置结果"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认处置": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
    RELATED_MODULES = ["safety", "venue"]

    def validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        etype = str(values.get("事件类型", "")).strip()
        if etype not in ("设施故障", "安全事故", "人员异常", "自然灾害", "其他"):
            errors.append(f"事件类型 {etype} 不在允许范围")
        # 跨模块校验：发生位置应在已知场馆或展位范围内
        location = str(values.get("发生位置", "")).strip()
        if location:
            booth_no = location.split("顶部")[0].split("入口")[0].strip()
            if booth_no:
                booth = store.find_booth(booth_no)
                if booth is None:
                    # not necessarily an error for generic locations like "主通道"
                    pass
        return errors

    def validate_action(self, entry_id: int, action: str) -> tuple[bool, str]:
        if action == "确认处置":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return False, "事件记录不存在"
            # 仍被本事件封闭的展位必须先完成复查、解除限制，才能确认处置
            for closure in store.incident_closures:
                if closure["incident_id"] == entry_id and closure["status"] == incident_control.CLOSURE_OPEN:
                    return False, (
                        f"事件 {entry_id} 在展位 {closure['booth_no']} 仍处于封闭中，"
                        f"请先提交复查报告并解除限制"
                    )
        return True, ""

    def domain_snapshot(self) -> dict[str, Any]:
        base = super().domain_snapshot()
        rows = self.related_rows("incident")
        by_type: dict[str, int] = {}
        for r in rows:
            t = str(r.get("事件类型", "未分类"))
            by_type[t] = by_type.get(t, 0) + 1
        base["by_type"] = by_type
        base["control"] = incident_control.control_summary()
        return base
