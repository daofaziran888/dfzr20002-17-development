"""突发事件封闭与复查控制路由：批量封闭、复查许可、按展位恢复与进场门禁。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import incident_control as control

incident_control_router = APIRouter(prefix="/api/incident-control", tags=["事件封闭与复查"])


class BatchClosePayload(BaseModel):
    incident_ids: list[int] = Field(default_factory=list)
    booths: list[str] | None = None
    operator: str = ""
    remark: str = ""


class RecheckReportPayload(BaseModel):
    team: str
    conclusion: str
    summary: str
    report_no: str = ""


class SafetyRecheckPayload(BaseModel):
    """安全巡检台按「事件 + 受影响展位」提交复查报告，无需先查许可 id。"""

    incident_id: int
    booth_no: str
    team: str
    conclusion: str
    summary: str
    report_no: str = ""


@incident_control_router.post("/batch-close")
def batch_close(payload: BatchClosePayload) -> dict[str, Any]:
    """批量封闭事件影响的展位，并按事件开具复查许可（重复提交不重复封闭）。"""
    result = control.batch_close_incidents(
        payload.incident_ids,
        operator=payload.operator,
        remark=payload.remark,
        booths=payload.booths,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["reason"])
    return result


@incident_control_router.get("/closures")
def list_closures(
    booth_no: str | None = Query(default=None),
    incident_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """封闭记录列表。"""
    items = control.list_closures(booth_no=booth_no, incident_id=incident_id, status=status)
    return {"items": items, "total": len(items)}


@incident_control_router.get("/permits")
def list_permits(
    booth_no: str | None = Query(default=None),
    team: str | None = Query(default=None),
    status: str | None = Query(default=None),
    incident_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """复查许可列表：可按展位、复查班组、状态过滤。"""
    items = control.list_permits(
        booth_no=booth_no, team=team, status=status, incident_id=incident_id)
    return {"items": items, "total": len(items)}


@incident_control_router.post("/permits/{permit_id}/report")
def submit_report(permit_id: int, payload: RecheckReportPayload) -> dict[str, Any]:
    """复查班组提交复查报告：办结许可，合格时只解除本笔事件的封闭。"""
    result = control.submit_recheck_report(
        permit_id,
        team=payload.team,
        conclusion=payload.conclusion,
        summary=payload.summary,
        report_no=payload.report_no,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result.get("reason", "复查报告提交失败"))
    return result


@incident_control_router.get("/safety/permits")
def safety_permits(
    booth_no: str | None = Query(default=None),
    team: str | None = Query(default=None),
) -> dict[str, Any]:
    """安全巡检台打开与事件关联的复查许可，按受影响展位和班组过滤。"""
    items = control.safety_permit_view(booth_no=booth_no, team=team)
    return {"items": items, "total": len(items)}


@incident_control_router.post("/safety/recheck")
def safety_recheck(payload: SafetyRecheckPayload) -> dict[str, Any]:
    """安全巡检台按事件+受影响展位打开许可并提交复查报告。

    通过「事件+展位」定位该点位的待办许可，避免医护人员拿错别的
    展位的许可；班组权限、解除范围仍由领域服务统一判断。
    """
    permit = control.find_permit_for(payload.incident_id, payload.booth_no)
    if permit is None:
        raise HTTPException(
            status_code=404,
            detail=f"事件 {payload.incident_id} 在展位 {payload.booth_no} 没有待办复查许可",
        )
    result = control.submit_recheck_report(
        permit["id"],
        team=payload.team,
        conclusion=payload.conclusion,
        summary=payload.summary,
        report_no=payload.report_no,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result.get("reason", "复查报告提交失败"))
    return result


@incident_control_router.get("/incident/{incident_id}")
def incident_control_detail(incident_id: int) -> dict[str, Any]:
    """单条事件的封闭、许可与报告全貌。"""
    result = control.incident_control(incident_id)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["reason"])
    return result

@incident_control_router.get("/booth/{booth_no}")
def booth_control_detail(booth_no: str) -> dict[str, Any]:
    """按展位查看：还能办哪些复查、能不能进场。"""
    result = control.booth_status(booth_no)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["reason"])
    return result


@incident_control_router.get("/summary")
def control_overview() -> dict[str, Any]:
    """封闭与复查状态汇总。"""
    return control.control_summary()
