"""摄影记录 -- 遗物和遗迹的专业摄影档案管理。上游依赖遗迹或遗物。

中断恢复规则：若照片记录关联了「失联摄影交件单」，归档动作必须先过交件单闸门
（原片未传完整不得出具已归档凭据；跨探方同号不得领取本片归档资格），
标准归档动作与交件单流程使用同一确定性归档凭据号，保证同一交件不重复登记。
"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PhotographyLogService(BaseModuleService):
    MODULE = "photography_log"
    ENTITY = "照片档案"
    LIST_FIELDS = ["拍摄对象", "拍摄类型", "拍摄角度", "比例尺", "存储位置", "拍摄人", "拍摄日期", "备注说明", "交件单号", "影像编号"]
    REQUIRED_FIELDS = ["拍摄对象", "拍摄类型", "拍摄角度"]
    STATUS_ORDER = ["待整理", "已整理", "已归档", "需重拍"]
    ACTION_RULES = {"整理归档": "已整理", "添加标注": "已归档", "申请重拍": "需重拍"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "拍摄对象"
    LINK_TARGET = "feature_record"
    LINK_TARGET_FIELD = "遗迹编号"
    CROSS_CHECK = [
        {"actions": ["整理归档"], "module": "feature_record",
         "link_field": "拍摄对象", "target_field": "遗迹编号",
         "require_statuses": ["已记录", "已绘图"], "require_exists": True},
    ]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 归档前先核验失联摄影交件单（中断未传完整 / 跨探方碰撞一律阻断）
        entry = store.find(self.MODULE, entry_id)
        if entry is not None and action in ("整理归档", "添加标注"):
            from app.services.photo_handover import handover_service
            blocked = handover_service.photo_archive_blocker(entry, action)
            if blocked:
                return None, blocked
        entry, message = super()._run_action(entry_id, action)
        if entry is not None and action == "添加标注":
            from app.services.photo_handover import handover_service
            handover_service.stamp_photo_credential(entry, action)
        return entry, message

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is not None and action == "添加标注":
            from app.services.photo_handover import handover_service
            handover_service.sync_photo_archived(entry)
        return entry, message
