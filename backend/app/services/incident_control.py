"""突发事件封闭与复查控制：批量封闭、复查许可、按展位解除限制。

业务背景
--------
突发事件原先只能逐条登记，处置结果没有落到展位管控上。本模块把
「事件登记」之后的处置闭环补上：

1. 一条事件可以一次性批量封闭它影响到的所有展位；同一事件重复提交
   不会多出一条有效封闭记录（按 事件+展位 去重）。
2. 每笔封闭同时开具一张与事件关联的复查许可，交给该事件的处置班组
   （即复查班组）办理；别的班组拿不到、也办不了这个点位的许可。
3. 只有提交了复查报告（且结论合格），对应许可才办结、对应封闭才解除。
4. 解除永远只针对「这一笔封闭」。同一展位的其它封闭记录（例如另一类
   事故）继续有效，绝不会被连带撤掉。

数据放在 store.incident_closures / recheck_permits / recheck_reports，
不占用 18 个业务模块的统计口径。
"""
from __future__ import annotations

import re
import time
from typing import Any

from app.store import store

CLOSURE_OPEN = "封闭中"
CLOSURE_LIFTED = "已解除"

PERMIT_PENDING = "待复查"
PERMIT_DONE = "已办结"
PERMIT_VOID = "已失效"

REPORT_PASS = "合格"
REPORT_FAIL = "不合格"
CONCLUSIONS = (REPORT_PASS, REPORT_FAIL)

# 事件发生位置里常见的方位后缀，用于从 "BOOT-A01顶部" 反查展位
LOCATION_SUFFIXES = ("展位", "展台", "顶部", "入口", "内部", "外围", "门前", "区域")


# ---------- 位置 → 受影响展位 ----------

def affected_booths(location: str) -> list[str]:
    """把事件发生位置解析成受影响展位编号列表。

    先按已知展位编号做包含匹配（可识别 "BOOT-A01、BOOT-A02交界处"），
    匹配不到再按方位后缀切分。两者都识别不出时返回空列表，表示这是
    通道/场馆级的区域事件。
    """
    text = str(location or "").strip()
    if not text:
        return []

    booths: list[str] = []
    for booth in store.rows("booth"):
        booth_no = str(booth.get("展位编号", "")).strip()
        if booth_no and booth_no in text and booth_no not in booths:
            booths.append(booth_no)
    if booths:
        return booths

    candidate = text
    for suffix in LOCATION_SUFFIXES:
        if suffix in candidate:
            candidate = candidate.split(suffix)[0]
    candidate = candidate.strip()
    if candidate and store.find_booth(candidate) is not None:
        return [candidate]

    # 兼容 "A02"、"A02展位" 这类简写：按编号尾部匹配唯一展位
    shorthand = re.sub(r"^BOOT[-_]?", "", text, flags=re.IGNORECASE)
    for suffix in LOCATION_SUFFIXES:
        shorthand = shorthand.split(suffix)[0]
    shorthand = shorthand.strip().upper()
    if shorthand:
        matched = [
            str(booth.get("展位编号", ""))
            for booth in store.rows("booth")
            if str(booth.get("展位编号", "")).upper().endswith(shorthand)
        ]
        if len(matched) == 1:
            return matched
    return []


def incident_scope(incident: dict[str, Any]) -> list[dict[str, Any]]:
    """返回事件需要封闭的作用域（展位级优先，否则退化为区域级）。"""
    location = str(incident.get("发生位置", ""))
    booths = affected_booths(location)
    if booths:
        return [{"booth_no": booth_no, "scope": "展位"} for booth_no in booths]
    return [{"booth_no": location.strip(), "scope": "区域"}]


# ---------- 查询辅助 ----------

def _closure_for(incident_id: int, booth_no: str) -> dict[str, Any] | None:
    """同一事件在同一展位最多只有一条封闭记录（无论是否已解除）。"""
    for closure in store.incident_closures:
        if closure["incident_id"] == incident_id and closure["booth_no"] == booth_no:
            return closure
    return None


def _permits_of(closure_id: int) -> list[dict[str, Any]]:
    return [p for p in store.recheck_permits if p["closure_id"] == closure_id]


def _report_of_permit(permit_id: int) -> dict[str, Any] | None:
    for report in store.recheck_reports:
        if report["permit_id"] == permit_id:
            return report
    return None


def active_closures(booth_no: str) -> list[dict[str, Any]]:
    """展位当前仍然有效的封闭记录（只返回未解除的）。"""
    return [
        closure for closure in store.incident_closures
        if closure["booth_no"] == booth_no and closure["status"] == CLOSURE_OPEN
    ]


def _closure_payload(closure: dict[str, Any]) -> dict[str, Any]:
    incident = store.find("incident", closure["incident_id"]) or {}
    permits = _permits_of(closure["id"])
    pending = [p for p in permits if p["status"] == PERMIT_PENDING]
    reports = [
        _report_of_permit(p["id"]) for p in permits
    ]
    reports = [r for r in reports if r]
    return {
        **closure,
        "事件类型": closure.get("incident_type", ""),
        "处置结果": incident.get("处置结果", ""),
        "发生位置": incident.get("发生位置", ""),
        "permits": [_permit_payload(p) for p in permits],
        "open_permits": [p["id"] for p in pending],
        "reports": reports,
        "has_pending_permit": len(pending) > 0,
    }


def _permit_payload(permit: dict[str, Any]) -> dict[str, Any]:
    report = _report_of_permit(permit["id"])
    return {
        **permit,
        "report": report,
        "can_submit_report": permit["status"] == PERMIT_PENDING,
    }


# ---------- 批量封闭 ----------

def batch_close_incidents(
    incident_ids: list[int],
    *,
    operator: str = "",
    remark: str = "",
    booths: list[str] | None = None,
) -> dict[str, Any]:
    """批量封闭突发事件影响的展位，并开具与事件关联的复查许可。

    - 同一事件重复提交：已有未解除封闭时返回 `already_closed`，不再新建；
      已解除的事件再次提交同样返回 `already_lifted`，不会重新封一次。
    - 请求里的重复 id 会被去重，一条事件在一个展位只会产生一条封闭记录。
    """
    unique_ids: list[int] = []
    for raw in incident_ids:
        try:
            incident_id = int(raw)
        except (TypeError, ValueError):
            continue
        if incident_id not in unique_ids:
            unique_ids.append(incident_id)
    if not unique_ids:
        return {"ok": False, "reason": "至少选择一条突发事件才能批量封闭"}

    batch_id = f"BATCH-{int(time.time() * 1000)}-{len(store.incident_closures) + 1}"
    opened: list[dict[str, Any]] = []
    already_closed: list[dict[str, Any]] = []
    already_lifted: list[dict[str, Any]] = []
    unknown: list[int] = []

    for incident_id in unique_ids:
        incident = store.find("incident", incident_id)
        if incident is None:
            unknown.append(incident_id)
            continue
        if incident.get("status") == "已撤回":
            unknown.append(incident_id)
            continue

        scopes = incident_scope(incident)
        if booths:
            wanted = {str(b).strip() for b in booths if str(b).strip()}
            scopes = [s for s in scopes if s["booth_no"] in wanted]

        for scope in scopes:
            booth_no = scope["booth_no"]
            existing = _closure_for(incident_id, booth_no)
            if existing is not None:
                entry = {
                    "incident_id": incident_id,
                    "booth_no": booth_no,
                    "closure_id": existing["id"],
                    "status": existing["status"],
                }
                if existing["status"] == CLOSURE_OPEN:
                    already_closed.append(entry)
                else:
                    already_lifted.append(entry)
                continue

            opened.append(_open_closure(incident, batch_id=batch_id,
                                        booth_no=booth_no, scope=scope["scope"]))

    total_known = len(unique_ids) - len(unknown)
    ok = total_known > 0
    reason_parts: list[str] = []
    if opened:
        reason_parts.append(f"已封闭 {len(opened)} 个点位并开具复查许可")
    if already_closed:
        reason_parts.append(f"{len(already_closed)} 个点位此前已封闭，未重复封闭")
    if already_lifted:
        reason_parts.append(f"{len(already_lifted)} 个点位限制已解除，未重新封闭")
    if unknown:
        reason_parts.append(f"{len(unknown)} 条事件不存在或已撤回")

    return {
        "ok": ok,
        "reason": "；".join(reason_parts) or "没有可封闭的点位",
        "batch_id": batch_id if opened else "",
        "opened": opened,
        "already_closed": already_closed,
        "already_lifted": already_lifted,
        "unknown_incident_ids": unknown,
        "affected_booths": sorted({item["booth_no"] for item in opened}),
    }


def _open_closure(
    incident: dict[str, Any],
    *,
    batch_id: str,
    booth_no: str,
    scope: str,
) -> dict[str, Any]:
    incident_id = int(incident["id"])
    team = str(incident.get("处置班组", ""))

    closure_id = store.next_control_id("incident_closure")
    closure = {
        "id": closure_id,
        "incident_id": incident_id,
        "booth_no": booth_no,
        "scope": scope,
        "incident_type": str(incident.get("事件类型", "")),
        "team": team,
        "status": CLOSURE_OPEN,
        "batch_id": batch_id,
        "opened_at": time.time(),
        "lifted_at": None,
        "lift_reason": "",
        "permit_id": None,
    }
    store.incident_closures.append(closure)

    permit = _open_permit(closure, round_no=1)
    closure["permit_id"] = permit["id"]

    event = store.event_log.record(
        module="incident_closure",
        entry_id=closure_id,
        action="批量封闭",
        after={k: v for k, v in closure.items()},
        extra={
            "booth_no": booth_no,
            "incident_id": incident_id,
            "incident_type": closure["incident_type"],
            "scope": scope,
            "batch_id": batch_id,
            "permit_id": permit["id"],
        },
    )
    closure["open_event_id"] = event["id"]

    return {
        "closure_id": closure_id,
        "incident_id": incident_id,
        "booth_no": booth_no,
        "scope": scope,
        "incident_type": closure["incident_type"],
        "team": team,
        "status": CLOSURE_OPEN,
        "permit_id": permit["id"],
        "permit_status": permit["status"],
    }


def _open_permit(closure: dict[str, Any], *, round_no: int) -> dict[str, Any]:
    permit_id = store.next_control_id("recheck_permit")
    permit = {
        "id": permit_id,
        "permit_no": f"RC-{permit_id:04d}",
        "closure_id": closure["id"],
        "incident_id": closure["incident_id"],
        "booth_no": closure["booth_no"],
        "incident_type": closure.get("incident_type", ""),
        "team": closure.get("team", ""),
        "round": round_no,
        "status": PERMIT_PENDING,
        "created_at": time.time(),
        "closed_at": None,
        "report_id": None,
        "invalid_reason": "",
    }
    store.recheck_permits.append(permit)
    store.event_log.record(
        module="recheck_permit",
        entry_id=permit_id,
        action="开具复查许可",
        after={k: v for k, v in permit.items()},
        extra={
            "booth_no": permit["booth_no"],
            "incident_id": permit["incident_id"],
            "incident_type": permit["incident_type"],
            "closure_id": permit["closure_id"],
            "team": permit["team"],
        },
    )
    return permit


# ---------- 复查报告 ----------

def find_permit(permit_id: int) -> dict[str, Any] | None:
    for permit in store.recheck_permits:
        if permit["id"] == permit_id:
            return permit
    return None


def find_permit_for(incident_id: int, booth_no: str) -> dict[str, Any] | None:
    """按 事件+展位 找当前待办的复查许可（前端按事件办理时用）。"""
    closure = _closure_for(incident_id, booth_no)
    if closure is None:
        return None
    for permit in _permits_of(closure["id"]):
        if permit["status"] == PERMIT_PENDING:
            return permit
    return None


def safety_permit_view(
    *,
    booth_no: str | None = None,
    team: str | None = None,
) -> list[dict[str, Any]]:
    """巡检台视角的复查许可清单：带上事件类型、位置与当前结论。

    只列待办许可，受影响的展位和复查班组是唯一入口；同批封闭的其它
    展位许可不会被带出来，避免班组跨点位误办。
    """
    permits = list_permits(booth_no=booth_no, team=team, status=PERMIT_PENDING)
    for permit in permits:
        incident = store.find("incident", permit["incident_id"]) or {}
        closure = next(
            (c for c in store.incident_closures if c["id"] == permit["closure_id"]), None)
        permit["event_location"] = incident.get("发生位置", "")
        permit["event_result"] = incident.get("处置结果", "")
        permit["closure_status"] = closure["status"] if closure else ""
        permit["other_open_closures"] = [
            {
                "incident_id": c["incident_id"],
                "incident_type": c.get("incident_type", ""),
            }
            for c in active_closures(permit["booth_no"])
            if c["id"] != permit["closure_id"]
        ]
    return permits


def submit_recheck_report(
    permit_id: int,
    *,
    team: str,
    conclusion: str,
    summary: str,
    report_no: str = "",
) -> dict[str, Any]:
    """复查班组提交复查报告：办结许可，合格时解除对应的这一笔封闭。

    权限只认许可上登记的班组；办结和解除都只作用于本许可对应的封闭，
    同展位其它仍在封闭中的事件（例如另一类事故）不受影响。
    """
    permit = find_permit(permit_id)
    if permit is None:
        return {"ok": False, "reason": f"复查许可 {permit_id} 不存在"}

    team = str(team or "").strip()
    if not team:
        return {"ok": False, "reason": "请填写复查班组"}
    if team != str(permit.get("team", "")):
        return {
            "ok": False,
            "reason": f"复查许可 {permit.get('permit_no', '')} 属于{permit.get('team', '')}，"
                      f"{team}无权办理该点位",
        }

    closure = next((c for c in store.incident_closures if c["id"] == permit["closure_id"]), None)
    if closure is None:
        return {"ok": False, "reason": "复查许可关联的封闭记录不存在"}

    # 同一份报告重复提交按幂等处理：先于「已办结/已解除」判断，
    # 这样重试请求得到的是同一份报告，而不是一个错误。
    report_no = str(report_no or "").strip()
    if report_no:
        for report in store.recheck_reports:
            if report.get("report_no") == report_no:
                return {
                    "ok": True,
                    "duplicate": True,
                    "reason": f"复查报告 {report_no} 已提交过，未重复生成",
                    "report": report,
                    "permit": _permit_payload(permit),
                    "closure": _closure_payload(closure),
                    "lifted": report.get("lifted_closure", False),
                }

    if closure["status"] != CLOSURE_OPEN:
        return {
            "ok": False,
            "reason": f"展位 {permit['booth_no']} 的这笔限制已解除，无需再提交复查报告",
            "closure": _closure_payload(closure),
        }
    if permit["status"] != PERMIT_PENDING:
        existing = _report_of_permit(permit["id"])
        return {
            "ok": False,
            "reason": f"复查许可 {permit.get('permit_no', '')} 已{permit['status']}",
            "existing_report": existing,
            "permit": _permit_payload(permit),
        }

    conclusion = str(conclusion or "").strip()
    if conclusion not in CONCLUSIONS:
        return {"ok": False, "reason": f"复查结论必须是 {'/'.join(CONCLUSIONS)}"}
    summary = str(summary or "").strip()
    if not summary:
        return {"ok": False, "reason": "请填写复查报告说明"}

    report_id = store.next_control_id("recheck_report")
    report = {
        "id": report_id,
        "report_no": report_no or f"RR-{report_id:04d}",
        "permit_id": permit["id"],
        "permit_no": permit.get("permit_no", ""),
        "closure_id": closure["id"],
        "incident_id": permit["incident_id"],
        "booth_no": permit["booth_no"],
        "incident_type": permit.get("incident_type", ""),
        "team": team,
        "conclusion": conclusion,
        "summary": summary,
        "submitted_at": time.time(),
        "lifted_closure": False,
    }
    store.recheck_reports.append(report)

    permit["status"] = PERMIT_DONE
    permit["closed_at"] = time.time()
    permit["report_id"] = report_id

    store.event_log.record(
        module="recheck_report",
        entry_id=report_id,
        action="提交复查报告",
        after={k: v for k, v in report.items()},
        extra={
            "booth_no": report["booth_no"],
            "incident_id": report["incident_id"],
            "incident_type": report["incident_type"],
            "closure_id": closure["id"],
            "permit_id": permit["id"],
            "conclusion": conclusion,
            "team": team,
        },
    )
    store.event_log.record(
        module="recheck_permit",
        entry_id=permit["id"],
        action="办结复查许可",
        after={k: v for k, v in permit.items()},
        extra={
            "booth_no": permit["booth_no"],
            "incident_id": permit["incident_id"],
            "closure_id": closure["id"],
            "report_id": report_id,
            "conclusion": conclusion,
        },
    )

    lifted = False
    follow_up_permit = None
    if conclusion == REPORT_PASS:
        still_pending = [
            p for p in _permits_of(closure["id"])
            if p["status"] == PERMIT_PENDING
        ]
        # 该封闭下还有别的待办许可时先不解除，避免一笔恢复撤掉另一笔限制
        if not still_pending:
            _lift(closure, reason=f"复查报告 {report['report_no']} 合格", actor=team)
            report["lifted_closure"] = True
            lifted = True
    else:
        # 复查不合格：本许可办结，重新开具下一轮复查许可（同一班组）
        follow_up_permit = _open_permit(closure, round_no=int(permit.get("round", 1)) + 1)

    remaining = active_closures(permit["booth_no"])
    return {
        "ok": True,
        "reason": (
            f"复查报告已提交，展位 {permit['booth_no']} 的这笔限制已解除"
            if lifted else
            f"复查报告已提交，展位 {permit['booth_no']} 的这笔限制仍保持封闭"
        ),
        "report": report,
        "permit": _permit_payload(permit),
        "closure": _closure_payload(closure),
        "lifted": lifted,
        "follow_up_permit": follow_up_permit,
        "remaining_closures": [_closure_summary(c) for c in remaining],
        "booth": booth_status(permit["booth_no"]),
    }


def _lift(closure: dict[str, Any], *, reason: str, actor: str) -> dict[str, Any]:
    """解除单笔封闭。只改这一条记录，不动同展位的其它封闭。"""
    before = {k: v for k, v in closure.items()}
    closure["status"] = CLOSURE_LIFTED
    closure["lifted_at"] = time.time()
    closure["lift_reason"] = reason
    incident = store.find("incident", closure["incident_id"]) or {}
    still_open = [
        c for c in store.incident_closures
        if c["incident_id"] == closure["incident_id"] and c["status"] == CLOSURE_OPEN
    ]
    # 一条事件可能在多个展位同时封闭，全部解除后事件才算处置完成；
    # 只解除 A01 时 A02 的封闭仍然有效，事件保持未完成。
    if not still_open and incident:
        incident["status"] = "已确认"
        incident["pending"] = False
    store.event_log.record(
        module="incident_closure",
        entry_id=closure["id"],
        action="解除封闭",
        before=before,
        after={k: v for k, v in closure.items()},
        extra={
            "booth_no": closure["booth_no"],
            "incident_id": closure["incident_id"],
            "incident_type": closure.get("incident_type", ""),
            "reason": reason,
            "actor": actor,
            "event_location": incident.get("发生位置", ""),
        },
    )
    return closure


# ---------- 按事件 / 按展位看状态 ----------

def _closure_summary(closure: dict[str, Any]) -> dict[str, Any]:
    permits = _permits_of(closure["id"])
    pending = [p for p in permits if p["status"] == PERMIT_PENDING]
    return {
        "closure_id": closure["id"],
        "incident_id": closure["incident_id"],
        "booth_no": closure["booth_no"],
        "incident_type": closure.get("incident_type", ""),
        "team": closure.get("team", ""),
        "status": closure["status"],
        "permit_ids": [p["id"] for p in permits],
        "pending_permit_ids": [p["id"] for p in pending],
        "reports": [
            {"report_no": r["report_no"], "conclusion": r["conclusion"]}
            for p in permits for r in [_report_of_permit(p["id"])] if r
        ],
    }


def incident_control(incident_id: int) -> dict[str, Any]:
    """单条事件的封闭/复查全貌。"""
    incident = store.find("incident", incident_id)
    if incident is None:
        return {"ok": False, "reason": f"事件记录 {incident_id} 不存在"}
    closures = [c for c in store.incident_closures if c["incident_id"] == incident_id]
    return {
        "ok": True,
        "incident": incident,
        "affected_booths": affected_booths(str(incident.get("发生位置", ""))),
        "closures": [_closure_payload(c) for c in closures],
        "active_count": sum(1 for c in closures if c["status"] == CLOSURE_OPEN),
        "pending_permit_count": sum(
            1 for c in closures for p in _permits_of(c["id"]) if p["status"] == PERMIT_PENDING
        ),
    }


def entry_gate(booth_no: str) -> dict[str, Any]:
    """进场/交场门禁：展位仍有未解除的封闭时不予放行。"""
    blocking = active_closures(booth_no)
    if not blocking:
        return {
            "allowed": True,
            "reason": f"展位 {booth_no} 没有未解除的突发事件限制",
            "blocking_closures": [],
        }
    details = [
        {
            "closure_id": c["id"],
            "incident_id": c["incident_id"],
            "incident_type": c.get("incident_type", ""),
            "pending_permit_ids": [p["id"] for p in _permits_of(c["id"])
                                   if p["status"] == PERMIT_PENDING],
        }
        for c in blocking
    ]
    labels = "、".join(f"事件{d['incident_id']}（{d['incident_type']}）" for d in details)
    return {
        "allowed": False,
        "reason": f"展位 {booth_no} 仍被{len(blocking)}笔突发事件封闭：{labels}",
        "blocking_closures": details,
    }


def booth_status(booth_no: str) -> dict[str, Any]:
    """按展位查看：还能办哪些复查、能不能进场。

    只统计该展位自己的封闭记录，因此同一批封闭里 A01 的复查结论
    不会影响 A02，A02 的另一类事故也不会被 A01 的报告带走。
    """
    booth = store.find_booth(booth_no)
    if booth is None:
        return {"ok": False, "reason": f"展位 {booth_no} 不存在"}

    closures = [
        c for c in store.incident_closures if c["booth_no"] == booth_no
    ]
    active = [c for c in closures if c["status"] == CLOSURE_OPEN]

    recheck_actions: list[dict[str, Any]] = []
    restrictions: list[dict[str, Any]] = []
    for closure in active:
        permits = _permits_of(closure["id"])
        pending = [p for p in permits if p["status"] == PERMIT_PENDING]
        reports = [r for p in permits for r in [_report_of_permit(p["id"])] if r]
        restrictions.append({
            "closure_id": closure["id"],
            "incident_id": closure["incident_id"],
            "incident_type": closure.get("incident_type", ""),
            "team": closure.get("team", ""),
            "opened_at": closure.get("opened_at"),
            "batch_id": closure.get("batch_id", ""),
            "permit_id": pending[0]["id"] if pending else None,
            "report_conclusions": [r["conclusion"] for r in reports],
            "can_recheck": bool(pending),
        })
        if pending:
            permit = pending[0]
            recheck_actions.append({
                "action": "提交复查报告",
                "permit_id": permit["id"],
                "permit_no": permit.get("permit_no", ""),
                "closure_id": closure["id"],
                "incident_id": closure["incident_id"],
                "incident_type": closure.get("incident_type", ""),
                "booth_no": booth_no,
                "team": permit.get("team", ""),
                "round": permit.get("round", 1),
                "allowed": True,
                "reason": f"向{permit.get('team', '')}办理第{permit.get('round', 1)}轮复查",
            })
        else:
            recheck_actions.append({
                "action": "提交复查报告",
                "permit_id": None,
                "closure_id": closure["id"],
                "incident_id": closure["incident_id"],
                "incident_type": closure.get("incident_type", ""),
                "booth_no": booth_no,
                "allowed": False,
                "reason": "本笔事件没有待办复查许可",
            })

    gate = entry_gate(booth_no)
    return {
        "ok": True,
        "booth_no": booth_no,
        "booth": booth,
        "restrictions": restrictions,
        "active_closure_count": len(active),
        "active_incident_ids": [c["incident_id"] for c in active],
        "recheck_actions": recheck_actions,
        "entry": {
            "action": "进场",
            "allowed": gate["allowed"],
            "reason": gate["reason"],
            "blocking_closures": gate["blocking_closures"],
        },
        "closures": [_closure_summary(c) for c in closures],
    }


# ---------- 列表 / 汇总 ----------

def list_closures(
    *,
    booth_no: str | None = None,
    incident_id: int | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(store.incident_closures)
    if booth_no:
        rows = [c for c in rows if c["booth_no"] == booth_no]
    if incident_id is not None:
        rows = [c for c in rows if c["incident_id"] == incident_id]
    if status:
        rows = [c for c in rows if c["status"] == status]
    return [_closure_payload(c) for c in sorted(rows, key=lambda c: c["id"])]


def list_permits(
    *,
    booth_no: str | None = None,
    team: str | None = None,
    status: str | None = None,
    incident_id: int | None = None,
) -> list[dict[str, Any]]:
    rows = list(store.recheck_permits)
    if booth_no:
        rows = [p for p in rows if p["booth_no"] == booth_no]
    if team:
        rows = [p for p in rows if p["team"] == team]
    if status:
        rows = [p for p in rows if p["status"] == status]
    if incident_id is not None:
        rows = [p for p in rows if p["incident_id"] == incident_id]
    return [_permit_payload(p) for p in sorted(rows, key=lambda p: p["id"])]


def list_reports(
    *,
    booth_no: str | None = None,
    incident_id: int | None = None,
) -> list[dict[str, Any]]:
    rows = list(store.recheck_reports)
    if booth_no:
        rows = [r for r in rows if r["booth_no"] == booth_no]
    if incident_id is not None:
        rows = [r for r in rows if r["incident_id"] == incident_id]
    return sorted(rows, key=lambda r: r["id"])


def control_summary() -> dict[str, Any]:
    """封闭与复查的全局汇总，供看板读取。"""
    open_closures = [c for c in store.incident_closures if c["status"] == CLOSURE_OPEN]
    pending_permits = [p for p in store.recheck_permits if p["status"] == PERMIT_PENDING]
    by_booth: dict[str, dict[str, Any]] = {}
    for closure in open_closures:
        item = by_booth.setdefault(closure["booth_no"], {
            "booth_no": closure["booth_no"],
            "active_closure_count": 0,
            "incident_ids": [],
            "incident_types": [],
        })
        item["active_closure_count"] += 1
        item["incident_ids"].append(closure["incident_id"])
        item["incident_types"].append(closure.get("incident_type", ""))

    return {
        "closure_count": len(store.incident_closures),
        "active_closure_count": len(open_closures),
        "lifted_closure_count": len(store.incident_closures) - len(open_closures),
        "pending_permit_count": len(pending_permits),
        "report_count": len(store.recheck_reports),
        "closed_booths": sorted(by_booth.values(), key=lambda b: b["booth_no"]),
        "pending_permits": [_permit_payload(p) for p in pending_permits],
    }
