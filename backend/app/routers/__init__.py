"""业务路由汇总：通用资源路由 + 跨模块会展引擎。"""
from __future__ import annotations

from app.routers.resource import router as resource_router
from app.routers.exhibition_routes import exhibition_router
from app.routers.incident_control_routes import incident_control_router

# Match fixed exhibition paths before /api/{module}/{entry_id}.
ROUTERS = [exhibition_router, incident_control_router, resource_router]
