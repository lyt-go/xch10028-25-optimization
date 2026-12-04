"""失联摄影交件单领域服务。

野外临时底片传输中断（如 IMG-713 上传一半）后，一张「失联摄影交件单」锚定
本次原交件的续办位置：

* 影像/底片编号（IMG-713）—— 原片身份；
* 野外临时待匹配编号（FIELD-713）—— 照片组查明的遗迹临时号；
* 本探方编号（TREN-xxxx）—— 编号跨探方碰撞时的核验范围；
* 关联的摄影档案与绘图档案（现场剖面图补报）。

所有恢复传输、绘图补报/扫描、正式遗迹号核定、摄影归档完成都收敛到同一张单，
因此：

1. 原片未传完整时绝不发放已归档凭据（``PHOTO_TRANSFER_INCOMPLETE``）；
2. 「缺图」（``DRAWING_MISSING``）与「没有完整影像」（``PHOTO_MISSING`` /
   ``PHOTO_TRANSFER_INCOMPLETE``）返回不同诊断码与后续动作；
3. 另一探方用过的同名临时编号不能领取本探方本片的归档资格
   （``FEATURE_CODE_CROSS_TRENCH_COLLISION``，按探方限定匹配）；
4. 同一交件重复恢复/重复完成只复用唯一摄影档案与唯一凭据，不登记成两个
   归档结果；复传后两条档案都能按原交件单号查到。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# --- 交件单状态（进入通用工作台状态列） -------------------------------------
STATUS_INTERRUPTED = "传输中断"
STATUS_RESUMED = "复传完成"
STATUS_NUMBERED = "正式号已核"
STATUS_ARCHIVED = "续办归档完成"

TICKET_STATUSES: list[str] = [
    STATUS_INTERRUPTED,
    STATUS_RESUMED,
    STATUS_NUMBERED,
    STATUS_ARCHIVED,
]
_STATUS_RANK = {
    STATUS_INTERRUPTED: 0,
    STATUS_RESUMED: 1,
    STATUS_NUMBERED: 2,
    STATUS_ARCHIVED: 3,
}

# 传输状态
TR_INTERRUPTED = "中断"
TR_RESUMING = "恢复中"
TR_DONE = "已传完"

# 编号核验状态
N_UNVERIFIED = "未核"
N_TEMP_OK = "临时号已核验"
N_FORMAL_OK = "正式号已核定"

# --- 诊断/结果码 -----------------------------------------------------------
PHOTO_MISSING = "PHOTO_NO_IMAGE"                       # 没有影像
PHOTO_INCOMPLETE = "PHOTO_TRANSFER_INCOMPLETE"        # 原片未传完整
PHOTO_COMPLETE = "PHOTO_TRANSFER_COMPLETE"
PHOTO_ARCHIVED = "PHOTO_ARCHIVED"

DRAWING_MISSING = "DRAWING_MISSING"                    # 缺图
DRAWING_REGISTERED = "DRAWING_REGISTERED"
DRAWING_SCANNED = "DRAWING_SCANNED"
DRAWING_ARCHIVED = "DRAWING_ARCHIVED"

MATCH_UNVERIFIED = "FEATURE_NUMBER_UNVERIFIED"
MATCH_SCOPED = "FEATURE_SCOPED_MATCH"
MATCH_COLLISION = "FEATURE_CODE_CROSS_TRENCH_COLLISION"

TICKET_NOT_FOUND = "HANDOVER_TICKET_NOT_FOUND"
MISSING_REQUIRED = "HANDOVER_MISSING_REQUIRED"

# --- 交件单字段名（中文规范键） --------------------------------------------
T_NO = "交件单号"
T_IMG = "影像编号"
T_TEMP = "临时编号"
T_PENDING = "待匹配编号"
T_TRENCH = "本探方"
T_FORMAL = "正式遗迹编号"
T_FORMAL_ID = "正式遗迹id"
T_TEMP_FEATURE_ID = "临时遗迹id"
T_REPORTER = "交件人"
T_DRAFTSMAN = "绘图员"
T_REASON = "中断原因"
T_TRANSFER_STATUS = "传输状态"
T_UPLOADED = "已传数量"
T_TOTAL = "总数量"
T_COMPLETE = "传输完整"
T_PHOTO_CODES = "现场照片清单"
T_NUMBER_STATE = "编号核验状态"
T_PHOTO_ID = "照片记录id"
T_DRAWING_ID = "绘图记录id"
T_DRAW_SCAN = "绘图扫描状态"
T_CREDENTIAL = "归档凭据编号"
T_EVENTS = "事件日志"
T_RECEIPT = "最近回执"

# 请求体可能使用的键名 -> 规范中文键
_ALIASES: dict[str, str] = {
    # 单号
    "ticket_no": T_NO, "ticket": T_NO, "handover_no": T_NO, "submission_no": T_NO,
    "交件单号": T_NO, "交件单编号": T_NO, "失联交件单号": T_NO, "单号": T_NO,
    # 影像/底片
    "image_code": T_IMG, "image_no": T_IMG, "image_id": T_IMG, "img_code": T_IMG,
    "photo_code": T_IMG, "photo_no": T_IMG, "film_code": T_IMG, "negative_code": T_IMG,
    "image": T_IMG, "img": T_IMG, "影像编号": T_IMG, "影像号": T_IMG,
    "底片编号": T_IMG, "原片编号": T_IMG, "底片号": T_IMG, "照片编号": T_IMG,
    # 临时待匹配编号
    "temp_feature_code": T_TEMP, "temp_code": T_TEMP, "temporary_code": T_TEMP,
    "pending_code": T_PENDING, "pending_match_code": T_PENDING, "match_code": T_PENDING,
    "field_code": T_TEMP, "field_number": T_TEMP, "临时编号": T_TEMP,
    "野外临时编号": T_TEMP, "临时遗迹编号": T_TEMP, "待匹配编号": T_PENDING,
    "原待匹配编号": T_PENDING, "临时号": T_TEMP,
    # 探方（碰撞限定范围）
    "trench_code": T_TRENCH, "trench": T_TRENCH, "trench_id": T_TRENCH,
    "trench_no": T_TRENCH, "本探方": T_TRENCH, "探方编号": T_TRENCH,
    "所属探方": T_TRENCH, "探方": T_TRENCH,
    # 正式遗迹号
    "formal_code": T_FORMAL, "formal_feature_code": T_FORMAL, "formal_number": T_FORMAL,
    "formal_feature": T_FORMAL, "official_code": T_FORMAL, "正式遗迹编号": T_FORMAL,
    "正式编号": T_FORMAL, "正式遗迹号": T_FORMAL, "正式遗迹号码": T_FORMAL,
    # 人员/原因/备注
    "reporter": T_REPORTER, "handover_person": T_REPORTER, "archivist": T_REPORTER,
    "交件人": T_REPORTER, "归档员": T_REPORTER, "经办人": T_REPORTER,
    "draftsperson": T_DRAFTSMAN, "draftsman": T_DRAFTSMAN, "drawer": T_DRAFTSMAN,
    "绘图员": T_DRAFTSMAN, "制图员": T_DRAFTSMAN,
    "reason": T_REASON, "interrupt_reason": T_REASON, "failure_reason": T_REASON,
    "中断原因": T_REASON, "中断说明": T_REASON,
    "remark": "备注说明", "remarks": "备注说明", "note": "备注说明",
    "备注": "备注说明", "备注说明": "备注说明",
    # 进度
    "uploaded": T_UPLOADED, "uploaded_count": T_UPLOADED, "received": T_UPLOADED,
    "uploaded_files": T_UPLOADED, "已传数量": T_UPLOADED, "已传片数": T_UPLOADED,
    "total": T_TOTAL, "total_count": T_TOTAL, "total_files": T_TOTAL,
    "file_total": T_TOTAL, "总数量": T_TOTAL, "总片数": T_TOTAL, "文件总数": T_TOTAL,
    # 现场照片清单
    "photo_codes": T_PHOTO_CODES, "photos": T_PHOTO_CODES, "field_photos": T_PHOTO_CODES,
    "must_check_photos": T_PHOTO_CODES, "现场照片": T_PHOTO_CODES,
    "现场照片清单": T_PHOTO_CODES, "须查照片": T_PHOTO_CODES,
    # 绘图字段
    "drawing_code": "绘图编号", "drawing_no": "绘图编号", "draw_code": "绘图编号",
    "绘图编号": "绘图编号", "图号": "绘图编号",
    "drawing_type": "绘图类型", "draw_type": "绘图类型", "绘图类型": "绘图类型",
    "drawing_object": "绘图对象", "draw_object": "绘图对象", "绘图对象": "绘图对象",
    "drawing_date": "绘图日期", "绘图日期": "绘图日期",
    "drawing_material": "绘图材料", "绘图材料": "绘图材料",
    "scale": "绘图比例", "drawing_scale": "绘图比例", "绘图比例": "绘图比例",
    "drawer_name": "绘图人", "绘图人": "绘图人",
    "photo_type": "拍摄类型", "拍摄类型": "拍摄类型",
    "angle": "拍摄角度", "拍摄角度": "拍摄角度",
    "storage": "存储位置", "存储位置": "存储位置",
    "photographer": "拍摄人", "拍摄人": "拍摄人",
    "photo_date": "拍摄日期", "拍摄日期": "拍摄日期",
}

_TRUTHY = {"1", "true", "yes", "y", "是", "真", "完成", "已完成", "补报", "扫描"}
_FALSY = {"0", "false", "no", "n", "否", "假", "不"}


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def clean(value: Any) -> str:
    return str(value if value is not None else "").strip()


def as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    text = clean(value)
    if not text:
        return default
    digits = "".join(ch for ch in text if ch.isdigit() or ch == "-")
    try:
        return int(digits) if digits not in ("", "-") else default
    except ValueError:
        return default


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return clean(value).casefold() in _TRUTHY or clean(value) in _TRUTHY


def normalize_codes(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value if clean(v)]
    text = clean(value)
    if not text:
        return []
    for sep in ("，", "、", ";", "；", ",", "\n", "|"):
        text = text.replace(sep, ",")
    return [part.strip() for part in text.split(",") if part.strip()]


def normalize_payload(data: dict[str, Any] | None) -> dict[str, Any]:
    """把中英文混用的请求体归一为规范中文字段；未识别键原样保留在 ``_extra``。"""
    data = data or {}
    if "values" in data and isinstance(data["values"], dict):
        data = data["values"]
    result: dict[str, Any] = {}
    extra: dict[str, Any] = {}
    for raw_key, raw_value in data.items():
        key = str(raw_key).strip()
        canonical = _ALIASES.get(key) or _ALIASES.get(key.casefold())
        if canonical is None:
            canonical = _ALIASES.get(key.replace("_", "-").casefold())
        if canonical:
            # 规范键已有值时不覆盖（首个/显式中文键优先）
            if canonical not in result or result[canonical] in (None, "", []):
                result[canonical] = raw_value
        else:
            extra[key] = raw_value
    if extra:
        result["_extra"] = extra
    return result


class HandoverTicketService(BaseModuleService):
    MODULE = "photo_handover"
    ENTITY = "失联摄影交件单"
    LIST_FIELDS = [
        T_NO, T_IMG, T_TEMP, T_TRENCH, T_FORMAL,
        T_TRANSFER_STATUS, T_NUMBER_STATE, T_DRAW_SCAN, T_CREDENTIAL,
        T_REPORTER, T_DRAFTSMAN, T_REASON, "备注说明",
    ]
    REQUIRED_FIELDS = [T_IMG, T_TRENCH]
    STATUS_ORDER = TICKET_STATUSES
    # 通用动作分派（工作台按钮 / 通用动作接口）
    ACTION_RULES = {
        "恢复传输": STATUS_RESUMED,
        "复传": STATUS_RESUMED,
        "补报剖面图": STATUS_RESUMED,
        "补报现场剖面图": STATUS_RESUMED,
        "核验待匹配编号": STATUS_INTERRUPTED,
        "核验匹配": STATUS_INTERRUPTED,
        "核定正式编号": STATUS_NUMBERED,
        "确定正式遗迹号": STATUS_NUMBERED,
        "完成摄影归档": STATUS_ARCHIVED,
        "核对中断状态": STATUS_INTERRUPTED,
    }
    NEGATIVE_ACTIONS: list[str] = []

    # ------------------------------------------------------------------
    # 通用资源接口适配
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        result = self.register(values)
        if not result.get("ok"):
            return None, list(result.get("missing") or [T_IMG])
        return result["ticket"], []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        ticket = self.get_entry(entry_id)
        if ticket is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        handler_name = _GENERIC_DISPATCH.get(action)
        if handler_name is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        result = getattr(self, handler_name)(ticket[T_NO], {})
        if not result.get("ok"):
            return None, clean(result.get("message")) or "交件单动作执行失败"
        entry = result.get("ticket") or self.get_entry(entry_id)
        return entry, clean(result.get("message")) or f"{self.ENTITY}已{action}"

    # ------------------------------------------------------------------
    # 查找与装配
    # ------------------------------------------------------------------
    def get_ticket(self, ref: Any) -> dict[str, Any] | None:
        rows = store.rows(self.MODULE)
        return self._find_ticket(rows, ref)

    @staticmethod
    def _find_ticket(rows: list[dict[str, Any]], ref: Any) -> dict[str, Any] | None:
        text = clean(ref)
        if not text:
            return None
        if text.isdigit():
            match = next((r for r in rows if int(r.get("id", -1)) == int(text)), None)
            if match:
                return match
        for field in (T_NO, T_IMG):
            match = next((r for r in rows if clean(r.get(field)) == text), None)
            if match:
                return match
        for field in (T_TEMP, T_PENDING, T_FORMAL):
            matches = [r for r in rows if clean(r.get(field)) == text]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                return matches[0]
        return None

    def _linked_photo(self, ticket: dict[str, Any]) -> dict[str, Any] | None:
        photos = store.rows("photography_log")
        pid = ticket.get(T_PHOTO_ID)
        if pid:
            row = next((r for r in photos if r.get("id") == pid), None)
            if row:
                return row
        no = ticket.get(T_NO)
        img = ticket.get(T_IMG)
        return next(
            (r for r in photos
             if clean(r.get("交件单号")) == clean(no)
             or (img and clean(r.get("影像编号")) == clean(img))),
            None,
        )

    def _linked_drawing(self, ticket: dict[str, Any]) -> dict[str, Any] | None:
        drawings = store.rows("drawing_archive")
        did = ticket.get(T_DRAWING_ID)
        if did:
            row = next((r for r in drawings if r.get("id") == did), None)
            if row:
                return row
        no = ticket.get(T_NO)
        return next((r for r in drawings if clean(r.get("交件单号")) == clean(no)), None)

    @staticmethod
    def _photo_in_snap(ticket: dict[str, Any], photos: list[dict[str, Any]]) -> dict[str, Any] | None:
        pid = ticket.get(T_PHOTO_ID)
        if pid:
            row = next((r for r in photos if r.get("id") == pid), None)
            if row:
                return row
        no = ticket.get(T_NO)
        img = ticket.get(T_IMG)
        return next(
            (r for r in photos
             if clean(r.get("交件单号")) == clean(no)
             or (img and clean(r.get("影像编号")) == clean(img))),
            None,
        )

    @staticmethod
    def _drawing_in_snap(ticket: dict[str, Any], drawings: list[dict[str, Any]]) -> dict[str, Any] | None:
        did = ticket.get(T_DRAWING_ID)
        if did:
            row = next((r for r in drawings if r.get("id") == did), None)
            if row:
                return row
        no = ticket.get(T_NO)
        return next((r for r in drawings if clean(r.get("交件单号")) == clean(no)), None)

    def feature_matches(self, code: Any, trench: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """按遗迹编号 + 本探方限定解析遗迹；返回 (本探方匹配, 其他探方同号记录)。"""
        code_text = clean(code)
        trench_text = clean(trench)
        if not code_text:
            return [], []
        exact = [r for r in store.rows("feature_record") if clean(r.get("遗迹编号")) == code_text]
        scoped = [r for r in exact if clean(r.get("所属探方")) == trench_text] if trench_text else []
        foreign = [r for r in exact if clean(r.get("所属探方")) != trench_text] if trench_text else exact
        return scoped, foreign

    def detail(self, ref: Any) -> dict[str, Any] | None:
        ticket = self.get_ticket(ref)
        if ticket is None:
            return None
        return self.assemble(ticket)

    def assemble(self, ticket: dict[str, Any] | str) -> dict[str, Any]:
        if isinstance(ticket, str):
            resolved = self.get_ticket(ticket)
            if resolved is None:
                return {"ok": False, "code": TICKET_NOT_FOUND,
                        "message": f"失联摄影交件单 {ticket} 不存在"}
            ticket = resolved
        photo = self._linked_photo(ticket)
        drawing = self._linked_drawing(ticket)
        checks = self.diagnose(ticket, photo, drawing)
        receipt = self.build_receipt(ticket, photo, drawing)
        ticket[T_RECEIPT] = receipt
        return {
            "ok": True,
            "ticket": ticket,
            "photo_archive": photo,
            "drawing_archive": drawing,
            "archives": {"photo": photo, "drawing": drawing},
            "checks": checks,
            "receipt": receipt,
            "message": checks.get("summary", ""),
        }

    # ------------------------------------------------------------------
    # 诊断：缺图 vs 没有影像 / 未传完整，结果互不相同
    # ------------------------------------------------------------------
    def diagnose(
        self,
        ticket: dict[str, Any],
        photo: dict[str, Any] | None = None,
        drawing: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        photo = photo if photo is not None else self._linked_photo(ticket)
        drawing = drawing if drawing is not None else self._linked_drawing(ticket)
        photo_check = self._photo_check(ticket, photo)
        drawing_check = self._drawing_check(ticket, drawing)
        feature_check = self._feature_check(ticket)

        if photo_check["code"] in (PHOTO_ARCHIVED, PHOTO_COMPLETE):
            photo_phrase = "影像已完整恢复" if photo_check["code"] == PHOTO_COMPLETE else "影像已归档"
        elif photo_check["code"] == PHOTO_INCOMPLETE:
            photo_phrase = "原片未传完整（没有完整影像）"
        else:
            photo_phrase = "没有影像"
        if drawing_check["code"] == DRAWING_MISSING:
            drawing_phrase = "缺现场剖面图（缺图）"
        else:
            drawing_phrase = f"现场剖面图{drawing_check['state_label']}"

        summary = (
            f"交件单 {ticket.get(T_NO)} 当前续办状态：{drawing_phrase}；{photo_phrase}。"
            f"编号匹配：{feature_check['message']}"
        )
        next_actions: list[dict[str, str]] = []
        if drawing_check["code"] == DRAWING_MISSING:
            next_actions.append({
                "action": "submit_drawing",
                "hint": "绘图员凭交件单补交现场剖面图并办理扫描（中断时扫描动作可办）",
                "endpoint": f"POST /api/photo-handover/tickets/{ticket.get(T_NO)}/drawing",
            })
        if photo_check["code"] in (PHOTO_MISSING, PHOTO_INCOMPLETE):
            next_actions.append({
                "action": "resume",
                "hint": "归档员凭原交件单恢复/复传 IMG 原片；未传完整前不出具已归档凭据",
                "endpoint": f"POST /api/photo-handover/tickets/{ticket.get(T_NO)}/resume",
            })
        if feature_check["code"] == MATCH_UNVERIFIED:
            next_actions.append({
                "action": "verify_match",
                "hint": "在遗迹记录中按本探方核验临时编号，或核定正式遗迹编号",
                "endpoint": f"POST /api/photo-handover/tickets/{ticket.get(T_NO)}/verify-match",
            })
        if photo_check["code"] == PHOTO_COMPLETE and feature_check["code"] != MATCH_COLLISION:
            next_actions.append({
                "action": "complete_archive",
                "hint": "正式遗迹号确定后返回摄影归档完成原片，出具归档凭据（同一交件仅一条结果）",
                "endpoint": f"POST /api/photo-handover/tickets/{ticket.get(T_NO)}/complete-archive",
            })
        return {
            "photo": photo_check,
            "drawing": drawing_check,
            "feature": feature_check,
            "summary": summary,
            "next_actions": next_actions,
            # 便于调用方按不同结果码分支
            "result_codes": {
                "photo": photo_check["code"],
                "drawing": drawing_check["code"],
                "feature": feature_check["code"],
            },
        }

    def _photo_check(self, ticket: dict[str, Any], photo: dict[str, Any] | None) -> dict[str, Any]:
        no = clean(ticket.get(T_NO))
        img = clean(ticket.get(T_IMG))
        credential = clean(ticket.get(T_CREDENTIAL)) or clean(photo.get("归档凭据编号") if photo else "")
        if photo and (photo.get("status") == "已归档" or credential):
            return {
                "code": PHOTO_ARCHIVED,
                "state": "archived",
                "state_label": "已归档",
                "blocked": False,
                "credential": credential or f"GD-{img}",
                "photo_record_id": photo.get("id"),
                "message": f"原片 {img} 已传完整并完成摄影归档，归档凭据 {credential or f'GD-{img}'}",
            }
        if ticket.get(T_COMPLETE) or (photo and photo.get("传输完整")):
            return {
                "code": PHOTO_COMPLETE,
                "state": "complete",
                "state_label": "已复传完整",
                "blocked": False,
                "photo_record_id": photo.get("id") if photo else ticket.get(T_PHOTO_ID),
                "message": f"原片 {img} 已按交件单 {no} 恢复传完整，可返回摄影归档完成原片",
            }
        uploaded = as_int(ticket.get(T_UPLOADED))
        total = as_int(ticket.get(T_TOTAL))
        if uploaded > 0 or total > 0 or photo is not None:
            progress = f"已传 {uploaded}/{total}" if total else f"已传 {uploaded} 个分片"
            return {
                "code": PHOTO_INCOMPLETE,
                "state": "incomplete",
                "state_label": "传输中断",
                "blocked": True,
                "progress": {"uploaded": uploaded, "total": total},
                "photo_record_id": photo.get("id") if photo else None,
                "message": (
                    f"原片 {img} 传输中断（{progress}），原片没有传完整，"
                    f"不能给出已归档的凭据；请归档员凭失联摄影交件单 {no} 恢复传输"
                ),
            }
        return {
            "code": PHOTO_MISSING,
            "state": "missing",
            "state_label": "没有影像",
            "blocked": True,
            "photo_record_id": None,
            "message": (
                f"没有影像：{img} 的原片尚未登记任何传输分片，"
                f"交件单 {no} 下无完整影像，不能办理摄影归档凭据"
            ),
        }

    def _drawing_check(self, ticket: dict[str, Any], drawing: dict[str, Any] | None) -> dict[str, Any]:
        temp = clean(ticket.get(T_TEMP) or ticket.get(T_PENDING))
        if drawing is None:
            return {
                "code": DRAWING_MISSING,
                "state": "missing",
                "state_label": "缺图",
                "blocked": False,
                "drawing_record_id": None,
                "message": (
                    f"缺图：尚未收到绘图员凭临时编号 {temp or ticket.get(T_IMG)} 补报的现场剖面图；"
                    "绘图员现在可凭交件单办理补报与扫描（中断时扫描动作可办）"
                ),
            }
        status = clean(drawing.get("status"))
        if status == "已归档" or clean(ticket.get(T_DRAW_SCAN)) == "已归档":
            code, label = DRAWING_ARCHIVED, "已归档"
        elif status == "已扫描" or clean(ticket.get(T_DRAW_SCAN)) == "已扫描":
            code, label = DRAWING_SCANNED, "已扫描"
        else:
            code, label = DRAWING_REGISTERED, f"已登记（{status or '绘制中'}）"
        return {
            "code": code,
            "state": code.lower().replace("drawing_", ""),
            "state_label": label,
            "blocked": False,
            "drawing_record_id": drawing.get("id"),
            "drawing_code": drawing.get("绘图编号"),
            "drawing_type": drawing.get("绘图类型"),
            "message": (
                f"现场剖面图《{drawing.get('绘图编号') or drawing.get('绘图类型')}》"
                f"（绘图记录 #{drawing.get('id')}）已按交件单 {ticket.get(T_NO)} 关联，状态：{label}"
            ),
        }

    def _feature_check(self, ticket: dict[str, Any]) -> dict[str, Any]:
        trench = clean(ticket.get(T_TRENCH))
        formal = clean(ticket.get(T_FORMAL))
        temp = clean(ticket.get(T_TEMP) or ticket.get(T_PENDING))
        # 已核定正式号时以正式号为准
        if formal and clean(ticket.get(T_NUMBER_STATE)) == N_FORMAL_OK:
            scoped, foreign = self.feature_matches(formal, trench)
            if scoped:
                feat = scoped[0]
                return {
                    "code": MATCH_SCOPED,
                    "state": "formal_resolved",
                    "blocked": False,
                    "matched_code": formal,
                    "feature_id": feat.get("id"),
                    "message": f"正式遗迹编号 {formal} 已核到本探方 {trench} 的遗迹档案 #{feat.get('id')}（{feat.get('遗迹类型')}、{feat.get('status')}）",
                    "foreign_same_code": [{"id": r.get("id"), "trench": r.get("所属探方")} for r in foreign],
                }
            if foreign:
                return self._collision_check(ticket, formal, trench, foreign)
        code = formal or temp
        scoped, foreign = self.feature_matches(code, trench) if code else ([], [])
        if scoped:
            feat = scoped[0]
            return {
                "code": MATCH_SCOPED,
                "state": "temp_scoped",
                "blocked": False,
                "matched_code": code,
                "feature_id": feat.get("id"),
                "message": (
                    f"待匹配编号 {code} 查明属本探方 {trench} 的遗迹 #{feat.get('id')}"
                    f"（{feat.get('遗迹类型')}、状态 {feat.get('status')}）；正式编号{('已核定为 ' + formal) if formal else '尚未核完'}"
                ),
                "foreign_same_code": [{"id": r.get("id"), "trench": r.get("所属探方")} for r in foreign],
            }
        if foreign:
            return self._collision_check(ticket, code, trench, foreign)
        return {
            "code": MATCH_UNVERIFIED,
            "state": "unverified",
            "blocked": False,
            "matched_code": code,
            "message": f"编号 {code or '（空）'} 尚未在本探方 {trench} 的遗迹记录中核到，正式遗迹号待核定",
        }

    @staticmethod
    def _collision_check(ticket: dict[str, Any], code: str, trench: str, foreign: list[dict[str, Any]]) -> dict[str, Any]:
        used = "、".join(
            f"探方 {r.get('所属探方')}（遗迹 #{r.get('id')}，状态 {r.get('status')}）" for r in foreign
        )
        return {
            "code": MATCH_COLLISION,
            "state": "cross_trench_collision",
            "blocked": True,
            "matched_code": code,
            "foreign_matches": [
                {"id": r.get("id"), "code": r.get("遗迹编号"), "trench": r.get("所属探方"), "status": r.get("status")}
                for r in foreign
            ],
            "message": (
                f"编号 {code} 已被另一探方使用：{used}；另一探方用过的 {code} 不能领取本探方 {trench} "
                f"本片影像 {ticket.get(T_IMG)}（交件单 {ticket.get(T_NO)}）的归档资格，匹配必须限定本探方"
            ),
        }

    # ------------------------------------------------------------------
    # 回执：图纸员现在可交哪份材料 + 后续匹配须查哪些现场照片
    # ------------------------------------------------------------------
    def build_receipt(
        self,
        ticket: dict[str, Any],
        photo: dict[str, Any] | None = None,
        drawing: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        photo = photo if photo is not None else self._linked_photo(ticket)
        drawing = drawing if drawing is not None else self._linked_drawing(ticket)
        no = clean(ticket.get(T_NO))
        img = clean(ticket.get(T_IMG))
        temp = clean(ticket.get(T_TEMP) or ticket.get(T_PENDING))
        trench = clean(ticket.get(T_TRENCH))

        # 图纸员现在可交的材料
        if drawing is not None:
            material_name = clean(drawing.get("绘图类型")) or "现场剖面图"
            dcode = clean(drawing.get("绘图编号")) or f"绘图记录#{drawing.get('id')}"
            dstatus = clean(drawing.get("status"))
            next_scan = dstatus not in ("已扫描", "已归档")
            submit_text = (
                f"图纸员现在可凭交件单 {no} 提交/核验《{temp or img} 现场剖面图》"
                f"（{material_name}，绘图编号 {dcode}，绘图记录 #{drawing.get('id')}，当前状态 {dstatus}）"
            )
            materials = [{
                "材料": material_name,
                "图名/对象": f"{temp or img} 现场剖面图",
                "绘图编号": drawing.get("绘图编号"),
                "绘图记录id": drawing.get("id"),
                "当前状态": dstatus,
                "可办动作": ["扫描归档"] if next_scan else ["入库保存"],
                "关联原待匹配编号": temp,
                "关联交件单": no,
            }]
        else:
            submit_text = (
                f"图纸员现在可凭失联摄影交件单 {no} 用原待匹配编号 {temp or '（待补）'} "
                f"补交《{temp or img} 现场剖面图》扫描件；中断期间「扫描归档」动作可办，"
                "扫描件会直接关联到本交件，不会另立交件"
            )
            materials = [{
                "材料": f"{temp or img} 现场剖面图（补报）",
                "图名/对象": temp or img,
                "绘图编号": None,
                "绘图记录id": None,
                "当前状态": "缺图/待补报",
                "可办动作": ["登记补报", "扫描归档"],
                "关联原待匹配编号": temp,
                "关联交件单": no,
            }]

        # 后续匹配须查的现场照片
        photo_codes = normalize_codes(ticket.get(T_PHOTO_CODES))
        if img and img not in photo_codes:
            photo_codes.insert(0, img)
        must_check: list[dict[str, Any]] = []
        for code in photo_codes:
            linked = None
            if photo and clean(photo.get("影像编号")) == code:
                linked = photo
            else:
                linked = next(
                    (r for r in store.rows("photography_log")
                     if clean(r.get("影像编号")) == code or clean(r.get("拍摄对象")) == code),
                    None,
                )
            is_original = code == img
            check = self._photo_check(ticket, linked) if is_original else None
            must_check.append({
                "现场照片编号": code,
                "角色": "中断的野外临时底片/原片" if is_original else "待匹配现场照片",
                "照片记录id": linked.get("id") if linked else (ticket.get(T_PHOTO_ID) if is_original else None),
                "传输/归档状态": (check["state_label"] if check else (linked.get("status") if linked else "尚未登记")),
                "核验要点": "复传后核对影像与本探方遗迹、临时号/正式号是否一致",
            })
        # 交件单已关联但不在清单里的摄影档案也要列入
        if photo is not None and photo.get("id") and not any(
            m.get("照片记录id") == photo.get("id") for m in must_check
        ):
            must_check.append({
                "现场照片编号": clean(photo.get("影像编号")) or img,
                "角色": "交件单关联摄影档案",
                "照片记录id": photo.get("id"),
                "传输/归档状态": clean(photo.get("status")),
                "核验要点": "匹配正式遗迹号时逐张核对",
            })
        must_check_text = "、".join(m["现场照片编号"] for m in must_check)

        photo_check = self._photo_check(ticket, photo)
        hints = [
            f"本单限定探方 {trench}；若 {temp} 在其他探方也出现过，以本探方 {trench} 的遗迹记录为准。",
            photo_check["message"],
        ]
        if not drawing:
            hints.append("缺图与无影像分别处理：先补现场剖面图扫描，影像侧以恢复传输为准。")
        credential = clean(ticket.get(T_CREDENTIAL))
        return {
            "回执标题": "失联摄影交件续办回执",
            "回执编号": f"HZ-{no}",
            "交件单号": no,
            "原交件单号": no,
            "影像编号": img,
            "原待匹配编号": temp,
            "待匹配编号": temp,
            "本探方": trench,
            "生成时间": now_str(),
            # 需求点名的两项回执内容（键名与业务措辞对齐）
            "图纸员现在可交哪份材料": submit_text,
            "图纸员现在可交材料": submit_text,
            "可交材料明细": materials,
            "后续匹配须查的现场照片": must_check,
            "后续匹配须查照片编号": photo_codes,
            "后续匹配须查现场照片文本": must_check_text,
            "归档凭据": (
                {"凭据编号": credential, "影像编号": img, "状态": "已出具"}
                if credential else None
            ),
            "办理提示": hints,
            "结论码": {
                "photo": photo_check["code"],
                "drawing": (self._drawing_check(ticket, drawing)["code"]),
                "feature": self._feature_check(ticket)["code"],
            },
        }

    # ------------------------------------------------------------------
    # 1) 登记中断交件单（幂等：同一影像/单号沿用原交件）
    # ------------------------------------------------------------------
    def register(self, data: dict[str, Any] | None) -> dict[str, Any]:
        norm = normalize_payload(data)
        img = clean(norm.get(T_IMG))
        trench = clean(norm.get(T_TRENCH))
        missing = [name for name, value in ((T_IMG, img), (T_TRENCH, trench)) if not value]
        if missing:
            return {
                "ok": False,
                "code": MISSING_REQUIRED,
                "missing": missing,
                "message": "登记失联摄影交件单缺少必填项：" + "、".join(missing),
            }
        explicit_no = clean(norm.get(T_NO))
        ticket_no = explicit_no or f"JJD-{img}"
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            ticket = None
            duplicate = False
            if explicit_no:
                ticket = next((r for r in rows if clean(r.get(T_NO)) == ticket_no), None)
            if ticket is None:
                ticket = next((r for r in rows if clean(r.get(T_IMG)) == img), None)
            if ticket is not None:
                duplicate = True
                ticket["updated_at"] = now_str()
                ticket.setdefault(T_EVENTS, []).append({
                    "时间": now_str(), "事件": "再次登记同一交件",
                    "说明": "沿用原交件单续办位置，不另立交件",
                })
            else:
                new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
                temp = clean(norm.get(T_TEMP) or norm.get(T_PENDING))
                codes = normalize_codes(norm.get(T_PHOTO_CODES))
                if img and img not in codes:
                    codes.insert(0, img)
                formal = clean(norm.get(T_FORMAL))
                ticket = {
                    "id": new_id,
                    T_NO: ticket_no,
                    T_IMG: img,
                    T_TEMP: temp,
                    T_PENDING: temp,
                    T_TRENCH: trench,
                    T_FORMAL: formal,
                    T_FORMAL_ID: None,
                    T_TEMP_FEATURE_ID: None,
                    T_REPORTER: clean(norm.get(T_REPORTER)),
                    T_DRAFTSMAN: clean(norm.get(T_DRAFTSMAN)),
                    T_REASON: clean(norm.get(T_REASON)) or "野外临时底片传输失败，传输中断",
                    T_TRANSFER_STATUS: TR_INTERRUPTED,
                    T_UPLOADED: as_int(norm.get(T_UPLOADED)),
                    T_TOTAL: as_int(norm.get(T_TOTAL)),
                    T_COMPLETE: False,
                    T_PHOTO_CODES: codes,
                    T_NUMBER_STATE: N_FORMAL_OK if formal else N_UNVERIFIED,
                    T_PHOTO_ID: None,
                    T_DRAWING_ID: None,
                    T_DRAW_SCAN: "",
                    T_CREDENTIAL: "",
                    "status": STATUS_INTERRUPTED,
                    "pending": True,
                    "abnormal": True,
                    "备注说明": clean(norm.get("备注说明")),
                    "created_at": now_str(),
                    "updated_at": now_str(),
                    T_EVENTS: [{
                        "时间": now_str(),
                        "事件": "登记失联摄影交件单",
                        "说明": (
                            f"影像 {img} 上传中断；照片组查明临时编号 {temp or '（未填）'} "
                            f"属本探方 {trench} 的遗迹，正式编号尚未核完"
                        ),
                    }],
                }
                rows.append(ticket)
        resolved_no = clean(ticket.get(T_NO)) or ticket_no
        assembled = self.assemble(self.get_ticket(resolved_no))
        if duplicate:
            message = (
                f"交件单 {resolved_no}（影像 {img}）已登记过，归档员可凭原交件继续续办；"
                "同一交件不会重复登记成两个归档结果"
            )
        else:
            message = (
                f"已登记失联摄影交件单 {resolved_no}：{img} 的中断位置与原待匹配编号 "
                f"{ticket.get(T_TEMP) or '（待核）'} 已保留，可凭单恢复传输并接续绘图交件"
            )
        return {**assembled, "ok": True, "duplicate": duplicate, "message": message}

    # ------------------------------------------------------------------
    # 2) 恢复传输 / 复传：完成时唯一登记摄影档案（幂等）
    # ------------------------------------------------------------------
    def resume(self, ref: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        ticket = self.get_ticket(ref)
        if ticket is None:
            return {"ok": False, "code": TICKET_NOT_FOUND,
                    "message": f"失联摄影交件单 {clean(ref)} 不存在，无法恢复传输"}
        ticket_no = ticket[T_NO]
        with store.unit([self.MODULE, "photography_log"]) as snapshots:
            tickets = snapshots[self.MODULE]
            photos = snapshots["photography_log"]
            t = next(r for r in tickets if r["id"] == ticket["id"])

            existing_photo = self._photo_in_snap(t, photos)
            duplicate = bool(t.get(T_COMPLETE) and (t.get(T_PHOTO_ID) or existing_photo))

            has_progress_keys = any(
                k in data for k in (
                    "uploaded", "已传数量", "uploaded_count", "total", "总数量",
                    "files", "分片清单", "file_list", "complete", "完成", "partial",
                )
            )
            uploaded = as_int(data.get("uploaded", data.get("已传数量", t.get(T_UPLOADED))),
                              as_int(t.get(T_UPLOADED)))
            total = as_int(data.get("total", data.get("总数量", t.get(T_TOTAL))),
                           as_int(t.get(T_TOTAL)))
            files = data.get("files") or data.get("分片清单") or data.get("file_list") or []
            if isinstance(files, list) and files:
                uploaded = max(uploaded, len(files))
                if not total:
                    total = len(files)
            explicit_complete = truthy(data.get("complete", data.get("完成", False))) or data.get("finish") is True
            partial = truthy(data.get("partial"))
            if not has_progress_keys:
                will_complete = True  # 恢复传输动作即把剩余原片补齐
            elif partial and not explicit_complete:
                will_complete = False
            else:
                will_complete = bool(explicit_complete) or (total > 0 and uploaded >= total) or duplicate

            if not will_complete and not duplicate:
                t[T_UPLOADED] = uploaded
                t[T_TOTAL] = total
                t[T_TRANSFER_STATUS] = TR_RESUMING
                t["updated_at"] = now_str()
                self._add_event(t, "恢复传输（续传中）", f"已续传 {uploaded}/{total or '?'} 分片，原片仍未完整")
                complete_now = False
            else:
                # 完成复传
                target_total = total or as_int(t.get(T_TOTAL)) or uploaded or 1
                t[T_TOTAL] = target_total
                t[T_UPLOADED] = target_total
                t[T_COMPLETE] = True
                t[T_TRANSFER_STATUS] = TR_DONE
                if _STATUS_RANK.get(t.get("status"), 0) < _STATUS_RANK[STATUS_RESUMED]:
                    t["status"] = STATUS_RESUMED
                t["pending"] = True
                t["abnormal"] = False

                photo = existing_photo
                if photo is None:
                    pid = max((int(r.get("id", 0)) for r in photos), default=0) + 1
                    object_code = clean(t.get(T_FORMAL)) or clean(t.get(T_TEMP)) or t[T_IMG]
                    photo = {
                        "id": pid,
                        "拍摄对象": object_code,
                        "拍摄类型": clean(data.get("拍摄类型")) or clean(data.get("photo_type")) or "野外现场摄影",
                        "拍摄角度": clean(data.get("拍摄角度")) or clean(data.get("angle")) or "现场",
                        "比例尺": clean(data.get("比例尺")) or "",
                        "存储位置": clean(data.get("存储位置"))
                        or f"/archives/field-transfer/{ticket_no}/{t[T_IMG]}.jpg",
                        "拍摄人": clean(data.get("拍摄人")) or clean(t.get(T_REPORTER)) or "摄影组",
                        "拍摄日期": clean(data.get("拍摄日期")) or today_str(),
                        "备注说明": (
                            f"失联交件 {ticket_no} 复传原片 {t[T_IMG]}"
                            f"（临时编号 {t.get(T_TEMP, '')}，本探方 {t.get(T_TRENCH, '')}）"
                        ),
                        "status": "待整理",
                        "pending": True,
                        "abnormal": False,
                        T_NO: ticket_no,
                        T_IMG: t[T_IMG],
                        T_TEMP: t.get(T_TEMP, ""),
                        T_TRENCH: t.get(T_TRENCH, ""),
                        T_FORMAL: t.get(T_FORMAL, ""),
                        "来源": "失联交件恢复传输",
                        "传输完整": True,
                        T_CREDENTIAL: "",
                    }
                    photos.append(photo)
                    t[T_PHOTO_ID] = pid
                else:
                    t[T_PHOTO_ID] = photo.get("id")
                    photo[T_NO] = ticket_no
                    photo[T_IMG] = t[T_IMG]
                    photo["传输完整"] = True
                    if not photo.get(T_TEMP):
                        photo[T_TEMP] = t.get(T_TEMP, "")
                if not duplicate:
                    self._add_event(
                        t, "恢复传输完成",
                        f"原片 {t[T_IMG]} 已完整复传；摄影档案 #{photo.get('id')} 按原交件 {ticket_no} 唯一登记",
                    )
                t["updated_at"] = now_str()
                complete_now = True

        assembled = self.assemble(ticket_no)
        photo_entry = assembled["photo_archive"]
        if not complete_now:
            return {
                **assembled,
                "ok": True,
                "complete": False,
                "duplicate": False,
                "message": f"交件单 {ticket_no} 续传进行中（{uploaded}/{total or '?'}），原片仍未传完整，暂不出具归档凭据",
            }
        if duplicate:
            message = (
                f"交件单 {ticket_no} 的恢复传输此前已完成，同一交件未重复登记；"
                f"仍只有一条摄影档案 #{photo_entry.get('id')}（{ticket[T_IMG]}）"
            )
        else:
            message = (
                f"交件单 {ticket_no} 的原片 {ticket[T_IMG]} 已恢复传输完整，"
                f"摄影档案 #{photo_entry.get('id')} 已按原交件登记；"
                "可继续绘图交件核验与正式遗迹号核定，完成后返回摄影归档出具凭据"
            )
        return {**assembled, "ok": True, "complete": True, "duplicate": duplicate,
                "message": message, "photo_entry": photo_entry}

    # ------------------------------------------------------------------
    # 3) 绘图员凭交件单补报现场剖面图（含中断时可办的扫描动作核验）
    # ------------------------------------------------------------------
    def submit_drawing(self, ref: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        ticket = self.get_ticket(ref)
        if ticket is None:
            return {"ok": False, "code": TICKET_NOT_FOUND,
                    "message": f"失联摄影交件单 {clean(ref)} 不存在，绘图交件必须关联原交件单"}
        ticket_no = ticket[T_NO]
        # 绘图补报默认连同扫描归档一起受理（中断时该扫描动作可办）；显式 false 可只登记
        want_scan = True
        for key in ("scan", "扫描归档", "with_scan", "扫描"):
            if key in data:
                want_scan = truthy(data[key])
                break
        want_archive = False
        for key in ("archive", "入库保存", "with_archive"):
            if key in data:
                want_archive = truthy(data[key])
                break

        with store.unit([self.MODULE, "drawing_archive"]) as snapshots:
            tickets = snapshots[self.MODULE]
            drawings = snapshots["drawing_archive"]
            t = next(r for r in tickets if r["id"] == ticket["id"])
            drawing = self._drawing_in_snap(t, drawings)
            duplicate = drawing is not None

            temp = clean(data.get("绘图对象") or data.get("drawing_object") or t.get(T_TEMP) or t.get(T_PENDING))
            dcode = clean(data.get("绘图编号") or data.get("drawing_code"))
            if not dcode:
                dcode = f"DRAW-{temp or t[T_IMG]}-PROFILE"
                if any(clean(r.get("绘图编号")) == dcode and clean(r.get(T_NO)) != ticket_no for r in drawings):
                    dcode = f"DRAW-{temp or t[T_IMG]}-P{t['id']}"
            dtype = clean(data.get("绘图类型") or data.get("drawing_type")) or "现场剖面图"
            dperson = clean(data.get("绘图人") or data.get("drawer_name")) or clean(t.get(T_DRAFTSMAN)) or "绘图员"
            ddate = clean(data.get("绘图日期") or data.get("drawing_date")) or today_str()

            if drawing is None:
                did = max((int(r.get("id", 0)) for r in drawings), default=0) + 1
                target_status = "已归档" if want_archive else ("已扫描" if want_scan else "已完成")
                drawing = {
                    "id": did,
                    "绘图编号": dcode,
                    "绘图对象": temp,
                    "绘图类型": dtype,
                    "绘图比例": clean(data.get("绘图比例") or data.get("scale")),
                    "绘图材料": clean(data.get("绘图材料") or data.get("drawing_material")) or "扫描件",
                    "绘图人": dperson,
                    "绘图日期": ddate,
                    "备注说明": clean(data.get("备注说明") or data.get("remark"))
                    or f"传输中断后凭失联摄影交件单 {ticket_no} 补报的{dtype}",
                    "status": target_status,
                    "pending": target_status not in ("已扫描", "已归档"),
                    "abnormal": False,
                    T_NO: ticket_no,
                    "关联待匹配编号": temp,
                    T_TRENCH: t.get(T_TRENCH, ""),
                    T_FORMAL: t.get(T_FORMAL, ""),
                    "来源": "失联交件绘图补报",
                }
                drawings.append(drawing)
                t[T_DRAWING_ID] = did
            else:
                t[T_DRAWING_ID] = drawing.get("id")
                drawing[T_NO] = ticket_no
                drawing["关联待匹配编号"] = drawing.get("关联待匹配编号") or temp
                if want_archive:
                    drawing["status"] = "已归档"
                elif want_scan and drawing.get("status") not in ("已归档",):
                    drawing["status"] = "已扫描"
                duplicate = True

            # 绘图扫描归档必须检查失联摄影交件单：核验结论写回绘图记录与交件单
            scan_verdict = self._scan_verdict(t, drawing, want_scan or want_archive)
            drawing["交件单核验"] = scan_verdict["summary"]
            drawing.setdefault("交件单核验回执", None)
            t[T_DRAW_SCAN] = "已归档" if drawing["status"] == "已归档" else ("已扫描" if drawing["status"] == "已扫描" else "已完成")
            if not duplicate:
                self._add_event(
                    t,
                    "绘图员补报现场剖面图",
                    f"绘图记录 #{drawing['id']}（{dcode}，{dtype}）凭原待匹配编号 {temp} 关联交件单 {ticket_no}；"
                    f"扫描核验：{scan_verdict['summary']}",
                )
            elif want_scan and drawing["status"] == "已扫描":
                self._add_event(t, "绘图扫描核验", f"绘图记录 #{drawing['id']} 经交件单 {ticket_no} 核验扫描")
            t["updated_at"] = now_str()

        assembled = self.assemble(ticket_no)
        receipt = assembled["receipt"]
        photo_check = assembled["checks"]["photo"]
        if duplicate and drawing.get("status") == "已扫描":
            message = (
                f"交件单 {ticket_no} 下的现场剖面图 {dcode}（绘图记录 #{drawing['id']}）已存在并完成扫描核验，"
                "未重复登记绘图档案"
            )
        else:
            message = (
                f"绘图员补报的{dtype}《{temp}》已登记为绘图记录 #{drawing['id']}（{dcode}）"
                f"并通过交件单 {ticket_no} 扫描核验（状态：{drawing['status']}）。"
                f"回执：{receipt['图纸员现在可交哪份材料']}；"
                f"后续匹配须查现场照片：{receipt['后续匹配须查现场照片文本']}。"
                f"影像侧提示：{photo_check['message']}"
            )
        return {
            "ok": True,
            "duplicate": duplicate,
            "scan_check": scan_verdict,
            "message": message,
            "drawing_entry": assembled["drawing_archive"],
            "receipt": receipt,
            "checks": assembled["checks"],
            "ticket": assembled["ticket"],
        }

    def _scan_verdict(self, ticket: dict[str, Any], drawing: dict[str, Any], scan_requested: bool) -> dict[str, Any]:
        """绘图扫描归档对失联交件单的检查结论。中断期间扫描可办，但摄影凭据不放行。"""
        photo = self._linked_photo(ticket)
        photo_check = self._photo_check(ticket, photo)
        collision = self._feature_check(ticket)["code"] == MATCH_COLLISION
        if scan_requested:
            summary = (
                f"已检查失联摄影交件单 {ticket.get(T_NO)}：绘图 {drawing.get('绘图编号')} "
                f"按原待匹配编号 {ticket.get(T_TEMP) or ticket.get(T_PENDING)} 关联本探方 {ticket.get(T_TRENCH)}；"
                "中断期间「扫描归档」动作可办理，扫描件计入原交件"
            )
        else:
            summary = f"绘图交件已关联交件单 {ticket.get(T_NO)}（未要求扫描）"
        return {
            "checked_ticket": ticket.get(T_NO),
            "scan_allowed": True,
            "scan_state": drawing.get("status"),
            "photo_credential_issued": bool(ticket.get(T_CREDENTIAL)),
            "photo_blocked": photo_check["blocked"],
            "photo_code": photo_check["code"],
            "cross_trench_collision": collision,
            "summary": summary + f"；影像侧：{photo_check['message']}",
        }

    # ------------------------------------------------------------------
    # 4) 核验原待匹配编号（本探方限定，识别跨探方同号碰撞）
    # ------------------------------------------------------------------
    def verify_match(self, ref: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        ticket = self.get_ticket(ref)
        if ticket is None:
            return {"ok": False, "code": TICKET_NOT_FOUND,
                    "message": f"失联摄影交件单 {clean(ref)} 不存在"}
        code = clean(data.get("code") or data.get(T_TEMP) or data.get(T_PENDING)
                     or data.get("临时编号") or ticket.get(T_TEMP) or ticket.get(T_PENDING)
                     or ticket.get(T_FORMAL))
        trench = clean(data.get("trench_code") or data.get(T_TRENCH) or data.get("本探方") or ticket.get(T_TRENCH))
        scoped, foreign = self.feature_matches(code, trench) if code else ([], [])
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            t = next(r for r in rows if r["id"] == ticket["id"])
            if scoped:
                if clean(code) == clean(t.get(T_TEMP) or t.get(T_PENDING)):
                    t[T_TEMP_FEATURE_ID] = scoped[0].get("id")
                if clean(t.get(T_NUMBER_STATE)) == N_UNVERIFIED:
                    t[T_NUMBER_STATE] = N_TEMP_OK
                self._add_event(
                    t, "核验待匹配编号",
                    f"{code} 限定本探方 {trench} 匹配到遗迹 #{scoped[0].get('id')}"
                    f"（{scoped[0].get('遗迹类型')}，{scoped[0].get('status')}）",
                )
                ok, out_code, message = True, MATCH_SCOPED, self._feature_check(t)["message"]
            elif foreign:
                self._add_event(t, "待匹配编号跨探方碰撞",
                                f"{code} 在其他探方存在 {len(foreign)} 条同号记录，不得领取本片归档资格")
                check = self._collision_check(t, code, trench, foreign)
                ok, out_code, message = False, MATCH_COLLISION, check["message"]
            else:
                self._add_event(t, "核验待匹配编号未命中", f"本探方 {trench} 无 {code} 遗迹记录")
                ok, out_code, message = False, MATCH_UNVERIFIED, (
                    f"本探方 {trench} 的遗迹记录中没有编号 {code}，正式遗迹号尚不能核定"
                )
        assembled = self.assemble(ticket[T_NO])
        return {
            **assembled,
            "ok": ok,
            "code": out_code,
            "message": message,
            "match": {
                "code": code,
                "trench": trench,
                "scoped": [{"id": r.get("id"), "code": r.get("遗迹编号"), "status": r.get("status"),
                            "type": r.get("遗迹类型")} for r in scoped],
                "foreign": [{"id": r.get("id"), "code": r.get("遗迹编号"), "trench": r.get("所属探方"),
                             "status": r.get("status")} for r in foreign],
            },
        }

    # ------------------------------------------------------------------
    # 5) 核定正式遗迹号（必须落在本探方；跨探方同号拒绝）
    # ------------------------------------------------------------------
    def resolve_formal(self, ref: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        ticket = self.get_ticket(ref)
        if ticket is None:
            return {"ok": False, "code": TICKET_NOT_FOUND,
                    "message": f"失联摄影交件单 {clean(ref)} 不存在"}
        formal = clean(
            data.get("formal_code") or data.get("formal_feature_code") or data.get("formal_number")
            or data.get(T_FORMAL) or data.get("正式遗迹编号") or data.get("正式编号") or data.get("正式遗迹号")
        )
        if not formal:
            # 未给正式号时，退化为核验临时号
            return self.verify_match(ref, data)
        trench = clean(data.get("trench_code") or data.get(T_TRENCH) or ticket.get(T_TRENCH))
        scoped, foreign = self.feature_matches(formal, trench)
        if not scoped:
            if foreign:
                check = self._collision_check(ticket, formal, trench, foreign)
                return {
                    **self.assemble(ticket[T_NO]),
                    "ok": False, "code": MATCH_COLLISION, "message": check["message"],
                    "foreign_matches": check["foreign_matches"],
                }
            return {
                **self.assemble(ticket[T_NO]),
                "ok": False,
                "code": MATCH_UNVERIFIED,
                "message": f"本探方 {trench} 的遗迹记录中不存在正式遗迹编号 {formal}，请先在遗迹记录中登记并确认",
            }
        feature = scoped[0]
        with store.unit([self.MODULE, "photography_log", "drawing_archive"]) as snapshots:
            tickets = snapshots[self.MODULE]
            photos = snapshots["photography_log"]
            drawings = snapshots["drawing_archive"]
            t = next(r for r in tickets if r["id"] == ticket["id"])
            t[T_FORMAL] = formal
            t[T_FORMAL_ID] = feature.get("id")
            t[T_NUMBER_STATE] = N_FORMAL_OK
            if _STATUS_RANK.get(t.get("status"), 0) < _STATUS_RANK[STATUS_NUMBERED]:
                t["status"] = STATUS_NUMBERED
            for p in photos:
                if clean(p.get(T_NO)) == clean(t[T_NO]) or p.get("id") == t.get(T_PHOTO_ID):
                    p[T_FORMAL] = formal
            for d in drawings:
                if clean(d.get(T_NO)) == clean(t[T_NO]) or d.get("id") == t.get(T_DRAWING_ID):
                    d[T_FORMAL] = formal
            self._add_event(
                t, "核定正式遗迹号",
                f"正式遗迹编号 {formal}（遗迹 #{feature.get('id')}，本探方 {trench}）已核定，"
                "可返回摄影归档完成原片",
            )
            t["updated_at"] = now_str()
        assembled = self.assemble(ticket[T_NO])
        return {
            **assembled,
            "ok": True,
            "code": MATCH_SCOPED,
            "message": f"正式遗迹号 {formal} 已核定到本探方 {trench} 的遗迹 #{feature.get('id')}，两条档案已挂接该正式号",
            "formal_feature": {"id": feature.get("id"), "code": formal, "trench": trench,
                               "status": feature.get("status")},
        }

    # ------------------------------------------------------------------
    # 6) 返回摄影归档完成原片，出具归档凭据（同一交件幂等）
    # ------------------------------------------------------------------
    def complete_archive(self, ref: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        ticket = self.get_ticket(ref)
        if ticket is None:
            return {"ok": False, "code": TICKET_NOT_FOUND,
                    "message": f"失联摄影交件单 {clean(ref)} 不存在"}
        photo = self._linked_photo(ticket)
        photo_check = self._photo_check(ticket, photo)
        if photo_check["code"] in (PHOTO_MISSING, PHOTO_INCOMPLETE):
            return {
                "ok": False,
                "code": PHOTO_INCOMPLETE if photo_check["code"] == PHOTO_INCOMPLETE else PHOTO_MISSING,
                "message": photo_check["message"] + "；归档凭据不予出具",
                "checks": self.diagnose(ticket, photo),
                "receipt": self.build_receipt(ticket, photo),
            }
        # 跨探方碰撞：任何同号的外探方记录都不能领取本片资格
        code = clean(ticket.get(T_FORMAL)) or clean(ticket.get(T_TEMP) or ticket.get(T_PENDING))
        trench = clean(ticket.get(T_TRENCH))
        if code and trench:
            scoped, foreign = self.feature_matches(code, trench)
            if not scoped and foreign:
                check = self._collision_check(ticket, code, trench, foreign)
                return {"ok": False, "code": MATCH_COLLISION, "message": check["message"],
                        "foreign_matches": check["foreign_matches"],
                        "checks": self.diagnose(ticket, photo)}

        credential = f"GD-{ticket[T_IMG]}"
        with store.unit([self.MODULE, "photography_log"]) as snapshots:
            tickets = snapshots[self.MODULE]
            photos = snapshots["photography_log"]
            t = next(r for r in tickets if r["id"] == ticket["id"])
            p = self._photo_in_snap(t, photos)
            duplicate = bool((p and p.get("status") == "已归档") or t.get(T_CREDENTIAL))
            if p is None:
                pid = max((int(r.get("id", 0)) for r in photos), default=0) + 1
                p = {
                    "id": pid,
                    "拍摄对象": clean(t.get(T_FORMAL)) or clean(t.get(T_TEMP)) or t[T_IMG],
                    "拍摄类型": "野外现场摄影", "拍摄角度": "现场", "比例尺": "",
                    "存储位置": f"/archives/field-transfer/{t[T_NO]}/{t[T_IMG]}.jpg",
                    "拍摄人": clean(t.get(T_REPORTER)) or "摄影组", "拍摄日期": today_str(),
                    "备注说明": f"失联交件 {t[T_NO]} 完成原片归档 {t[T_IMG]}",
                    "status": "已归档", "pending": False, "abnormal": False,
                    T_NO: t[T_NO], T_IMG: t[T_IMG], T_TEMP: t.get(T_TEMP, ""),
                    T_TRENCH: t.get(T_TRENCH, ""), T_FORMAL: t.get(T_FORMAL, ""),
                    "来源": "失联交件摄影归档", "传输完整": True,
                }
                photos.append(p)
                t[T_PHOTO_ID] = pid
            p["status"] = "已归档"
            p["pending"] = False
            p["abnormal"] = False
            p[T_CREDENTIAL] = credential
            p[T_NO] = t[T_NO]
            p[T_IMG] = t[T_IMG]
            p["传输完整"] = True
            if clean(t.get(T_FORMAL)):
                p["拍摄对象"] = t[T_FORMAL]
            t[T_CREDENTIAL] = credential
            t["status"] = STATUS_ARCHIVED
            t["pending"] = False
            t["abnormal"] = False
            self._add_event(
                t, "摄影归档完成",
                f"原片 {t[T_IMG]} 归档完成，凭据 {credential}；同一交件仅保留一条摄影归档结果",
            )
            t["updated_at"] = now_str()

        assembled = self.assemble(ticket[T_NO])
        credential_obj = {
            "凭据编号": credential,
            "交件单号": ticket[T_NO],
            "影像编号": ticket[T_IMG],
            "正式遗迹编号": ticket.get(T_FORMAL) or ticket.get(T_TEMP),
            "本探方": ticket.get(T_TRENCH),
            "摄影记录id": assembled["photo_archive"].get("id") if assembled["photo_archive"] else ticket.get(T_PHOTO_ID),
            "出具时间": now_str(),
        }
        if duplicate:
            message = (
                f"交件单 {ticket[T_NO]} 的摄影归档凭据 {credential} 已存在，"
                "重复完成不会再登记第二个归档结果"
            )
        else:
            message = (
                f"原片 {ticket[T_IMG]} 已凭交件单 {ticket[T_NO]} 完成摄影归档，"
                f"出具归档凭据 {credential}；摄影档案与绘图档案均可按原交件单查到"
            )
        return {**assembled, "ok": True, "duplicate": duplicate,
                "message": message, "credential": credential_obj}

    def check(self, ref: Any) -> dict[str, Any]:
        assembled = self.detail(ref)
        if assembled is None:
            return {"ok": False, "code": TICKET_NOT_FOUND,
                    "message": f"失联摄影交件单 {clean(ref)} 不存在"}
        return {**assembled, "ok": True, "message": assembled["checks"]["summary"]}

    # ------------------------------------------------------------------
    # 与既有绘图/摄影通用动作的联动钩子
    # ------------------------------------------------------------------
    def ticket_for_drawing_entry(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        no = clean(entry.get(T_NO) or entry.get("交件单号"))
        if no:
            ticket = self.get_ticket(no)
            if ticket:
                return ticket
        did = entry.get("id")
        for ticket in store.rows(self.MODULE):
            if ticket.get(T_DRAWING_ID) == did:
                return ticket
        obj = clean(entry.get("绘图对象"))
        if obj:
            candidates = [
                t for t in store.rows(self.MODULE)
                if clean(t.get(T_TEMP) or t.get(T_PENDING)) == obj
                or clean(t.get(T_FORMAL)) == obj
            ]
            if len(candidates) == 1:
                return candidates[0]
            if candidates:
                trench = clean(entry.get(T_TRENCH) or entry.get("本探方"))
                scoped = [t for t in candidates if clean(t.get(T_TRENCH)) == trench] if trench else []
                return (scoped[0] if scoped else candidates[0])
        return None

    def stamp_drawing_ticket(self, entry: dict[str, Any], action: str) -> dict[str, Any] | None:
        """在绘图动作事务内调用：只读交件单并把关联信息盖到绘图记录上。"""
        ticket = self.ticket_for_drawing_entry(entry)
        if ticket is None:
            return None
        no = ticket[T_NO]
        if not entry.get(T_NO):
            entry[T_NO] = no
        if not entry.get("关联待匹配编号"):
            entry["关联待匹配编号"] = ticket.get(T_TEMP) or ticket.get(T_PENDING) or ""
        if not entry.get(T_TRENCH):
            entry[T_TRENCH] = ticket.get(T_TRENCH) or ""
        verdict = self._scan_verdict(ticket, entry, action in ("扫描归档", "入库保存"))
        entry["交件单核验"] = verdict["summary"]
        return {"ticket_no": no, "verdict": verdict,
                "message": f"绘图扫描归档已检查失联摄影交件单 {no}：{verdict['summary']}"}

    def sync_drawing_scan(self, entry: dict[str, Any]) -> None:
        """绘图动作事务提交后，把扫描结果回写交件单（独立事务）。"""
        ticket = self.ticket_for_drawing_entry(entry)
        if ticket is None:
            return
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            t = next((r for r in rows if r["id"] == ticket["id"]), None)
            if t is None:
                return
            t[T_DRAWING_ID] = entry.get("id")
            if entry.get("status") == "已归档":
                t[T_DRAW_SCAN] = "已归档"
            elif entry.get("status") == "已扫描":
                t[T_DRAW_SCAN] = "已扫描"
            self._add_event(t, "绘图扫描归档联动",
                            f"绘图记录 #{entry.get('id')}（{entry.get('绘图编号')}）扫描/归档动作已核对交件单")
            t["updated_at"] = now_str()

    def ticket_for_photo_entry(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        no = clean(entry.get(T_NO) or entry.get("交件单号"))
        if no:
            ticket = self.get_ticket(no)
            if ticket:
                return ticket
        img = clean(entry.get(T_IMG) or entry.get("影像编号"))
        if img:
            ticket = self.get_ticket(img)
            if ticket:
                return ticket
        pid = entry.get("id")
        for ticket in store.rows(self.MODULE):
            if ticket.get(T_PHOTO_ID) == pid:
                return ticket
        obj = clean(entry.get("拍摄对象"))
        if obj:
            candidates = [
                t for t in store.rows(self.MODULE)
                if clean(t.get(T_TEMP) or t.get(T_PENDING)) == obj
                or clean(t.get(T_FORMAL)) == obj
            ]
            if len(candidates) == 1:
                return candidates[0]
            if candidates:
                return candidates[0]
        return None

    def photo_archive_blocker(self, entry: dict[str, Any], action: str) -> str | None:
        """摄影归档动作前的交件单闸门；返回非空消息表示必须阻断。"""
        if action not in ("整理归档", "添加标注"):
            return None
        ticket = self.ticket_for_photo_entry(entry)
        if ticket is None:
            return None
        photo = self._linked_photo(ticket)
        check = self._photo_check(ticket, photo)
        if check["code"] in (PHOTO_MISSING, PHOTO_INCOMPLETE):
            return (
                f"照片档案 #{entry.get('id')} 关联失联摄影交件单 {ticket.get(T_NO)}：{check['message']}；"
                f"原片未传完整前不能执行「{action}」、不能给出已归档凭据。"
                "请归档员用该交件单恢复传输（/resume）后再完成摄影归档"
            )
        if action == "添加标注":
            code = clean(ticket.get(T_FORMAL)) or clean(ticket.get(T_TEMP) or ticket.get(T_PENDING))
            trench = clean(ticket.get(T_TRENCH))
            if code and trench:
                scoped, foreign = self.feature_matches(code, trench)
                if not scoped and foreign:
                    check2 = self._collision_check(ticket, code, trench, foreign)
                    return f"摄影归档被交件单资格校验阻断：{check2['message']}"
        return None

    def stamp_photo_credential(self, entry: dict[str, Any], action: str) -> dict[str, Any] | None:
        """标准摄影归档动作成功后，补齐凭据编号（与交件单流程同一确定性编号）。"""
        if action != "添加标注" or entry.get("status") != "已归档":
            return None
        ticket = self.ticket_for_photo_entry(entry)
        if ticket is None:
            return None
        credential = f"GD-{ticket.get(T_IMG)}"
        if not entry.get(T_CREDENTIAL):
            entry[T_CREDENTIAL] = credential
        if not entry.get(T_NO):
            entry[T_NO] = ticket.get(T_NO)
        return {"ticket_no": ticket.get(T_NO), "credential": credential}

    def sync_photo_archived(self, entry: dict[str, Any]) -> None:
        ticket = self.ticket_for_photo_entry(entry)
        if ticket is None:
            return
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            t = next((r for r in rows if r["id"] == ticket["id"]), None)
            if t is None:
                return
            credential = entry.get(T_CREDENTIAL) or f"GD-{t.get(T_IMG)}"
            t[T_CREDENTIAL] = credential
            t[T_PHOTO_ID] = entry.get("id")
            if _STATUS_RANK.get(t.get("status"), 0) < _STATUS_RANK[STATUS_ARCHIVED]:
                t["status"] = STATUS_ARCHIVED
            t["pending"] = False
            t["abnormal"] = False
            self._add_event(t, "摄影档案标准动作归档",
                            f"摄影记录 #{entry.get('id')} 经「添加标注」归档，凭据 {credential}")
            t["updated_at"] = now_str()

    @staticmethod
    def _add_event(ticket: dict[str, Any], event: str, detail: str = "") -> None:
        log = ticket.setdefault(T_EVENTS, [])
        log.append({"时间": now_str(), "事件": event, "说明": detail})
        if len(log) > 60:
            del log[:-60]


# 通用动作名 -> 服务方法
_GENERIC_DISPATCH: dict[str, str] = {
    "恢复传输": "resume",
    "复传": "resume",
    "补报剖面图": "submit_drawing",
    "补报现场剖面图": "submit_drawing",
    "核验待匹配编号": "verify_match",
    "核验匹配": "verify_match",
    "核对编号": "verify_match",
    "核定正式编号": "resolve_formal",
    "确定正式遗迹号": "resolve_formal",
    "完成摄影归档": "complete_archive",
    "完成原片归档": "complete_archive",
    "出具归档凭据": "complete_archive",
    "核对中断状态": "check",
}

# 单例，供其他领域服务钩子复用
handover_service = HandoverTicketService()
