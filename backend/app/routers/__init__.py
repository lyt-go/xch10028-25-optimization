"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import handover, resource

# 失联交件单的语义路由包含 /photo-handover/tickets/... 等多段路径，
# 必须先于通用资源路由注册，避免被 /{module}/{entry_id} 抢先匹配。
ROUTERS = [handover, resource]
