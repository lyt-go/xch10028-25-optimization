"""绘图档案 -- 遗迹和地层剖面绘图管理。上游依赖遗迹记录。

绘图扫描归档必须检查失联摄影交件单：若绘图对象（临时号/正式号）或记录上的
交件单号能关联到中断交件单，扫描动作仍可在中断期间受理，但会把扫描件关联到
原待匹配编号并在回执中说明影像侧尚未完成的事项；交件单状态随后同步。
"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class DrawingArchiveService(BaseModuleService):
    MODULE = "drawing_archive"
    ENTITY = "绘图记录"
    LIST_FIELDS = ["绘图编号", "绘图对象", "绘图类型", "绘图比例", "绘图材料", "绘图人", "绘图日期", "备注说明", "交件单号", "关联待匹配编号"]
    REQUIRED_FIELDS = ["绘图编号", "绘图对象", "绘图类型"]
    STATUS_ORDER = ["绘制中", "已完成", "已扫描", "已归档"]
    ACTION_RULES = {"完成绘图": "已完成", "扫描归档": "已扫描", "入库保存": "已归档"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "绘图对象"
    LINK_TARGET = "feature_record"
    LINK_TARGET_FIELD = "遗迹编号"
    CROSS_CHECK = [
        {"actions": ["完成绘图"], "module": "feature_record",
         "link_field": "绘图对象", "target_field": "遗迹编号",
         "require_statuses": ["已记录"], "require_exists": True},
    ]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super()._run_action(entry_id, action)
        if entry is not None and action in ("扫描归档", "入库保存"):
            from app.services.photo_handover import handover_service
            note = handover_service.stamp_drawing_ticket(entry, action)
            if note:
                message = f"{message}；{note['message']}"
                entry["交件单核验回执"] = note.get("verdict")
        return entry, message

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is not None and action in ("扫描归档", "入库保存"):
            from app.services.photo_handover import handover_service
            handover_service.sync_drawing_scan(entry)
        return entry, message
