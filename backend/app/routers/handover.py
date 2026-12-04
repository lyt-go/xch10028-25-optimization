"""失联摄影交件单恢复接口。

主路径族为 ``/api/photo-handover``，同时登记 ``/api/photo_handover``、
``/api/handover``、``/api/lost-contact``、``/api/photo-transfer`` 别名，
全部分派到同一个 ``HandoverTicketService``，避免入口命名差异导致数据分叉。

业务失败沿用全站约定：HTTP 200 + ``{"ok": false, "message": ...}``；
仅查询不存在的交件单返回 404。
"""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import APIRouter, Body, HTTPException, Query, Request

from app.services.photo_handover import handover_service

router = APIRouter(prefix="/api", tags=["失联摄影交件单"])

# 同一套语义接口的路径族别名
FAMILIES = (
    "photo-handover",
    "photo_handover",
    "handover",
    "lost-contact",
    "photo-transfer",
)

_QUERY_ALIASES = {
    "ticket_no": "交件单号",
    "ticket": "交件单号",
    "image_code": "影像编号",
    "image": "影像编号",
    "img": "影像编号",
    "temp_code": "临时编号",
    "temp_feature_code": "临时编号",
    "pending_code": "待匹配编号",
    "trench_code": "本探方",
    "trench": "本探方",
    "formal_code": "正式遗迹编号",
}


def _routes(suffix: str, methods: list[str]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """把同一个处理函数登记到所有路径族下。"""

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        for family in FAMILIES:
            router.add_api_route(f"/{family}{suffix}", fn, methods=methods)
        return fn

    return decorate


def _result(result: dict[str, Any]) -> dict[str, Any]:
    return result


# --- 交件单登记与查询 -------------------------------------------------------


@_routes("/tickets", ["POST"])
def create_ticket(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.register(payload)


@_routes("/tickets", ["GET"])
def list_tickets(
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    filters: dict[str, str] = {}
    for key, value in request.query_params.items():
        if key in ("keyword", "status", "page", "size"):
            continue
        canonical = _QUERY_ALIASES.get(key) or (key if key in handover_service.LIST_FIELDS else None)
        if canonical and str(value).strip():
            filters[canonical] = str(value).strip()
    items, total = handover_service.list_entries(
        filters=filters or None, keyword=keyword, status=status, page=page, size=size
    )
    return {"ok": True, "items": items, "total": total, "page": page, "size": size}


@_routes("/tickets/{ref}", ["GET"])
def get_ticket(ref: str) -> dict[str, Any]:
    detail = handover_service.detail(ref)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"失联摄影交件单 {ref} 不存在")
    return detail


@_routes("/tickets/{ref}/receipt", ["GET"])
def get_receipt(ref: str) -> dict[str, Any]:
    detail = handover_service.detail(ref)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"失联摄影交件单 {ref} 不存在")
    return {"ok": True, "交件单号": detail["ticket"].get("交件单号"), "receipt": detail["receipt"]}


@_routes("/tickets/{ref}/archives", ["GET"])
def get_archives(ref: str) -> dict[str, Any]:
    detail = handover_service.detail(ref)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"失联摄影交件单 {ref} 不存在")
    return {
        "ok": True,
        "交件单号": detail["ticket"].get("交件单号"),
        "photo_archive": detail["photo_archive"],
        "drawing_archive": detail["drawing_archive"],
        "archives": detail["archives"],
    }


@_routes("/by-submission/{ref}", ["GET"])
def get_by_submission(ref: str) -> dict[str, Any]:
    """按原交件单号查复传后的两条档案（摄影 + 绘图）。"""
    detail = handover_service.detail(ref)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"原交件 {ref} 没有对应的失联摄影交件单")
    ticket = detail["ticket"]
    return {
        "ok": True,
        "原交件单号": ticket.get("交件单号"),
        "影像编号": ticket.get("影像编号"),
        "原待匹配编号": ticket.get("临时编号") or ticket.get("待匹配编号"),
        "本探方": ticket.get("本探方"),
        "photo_archive": detail["photo_archive"],
        "drawing_archive": detail["drawing_archive"],
        "both_found": bool(detail["photo_archive"] and detail["drawing_archive"]),
        "receipt": detail["receipt"],
    }


# --- 中断恢复生命周期动作 ----------------------------------------------------


@_routes("/tickets/{ref}/check", ["POST", "GET"])
def check_ticket(ref: str) -> dict[str, Any]:
    return handover_service.check(ref)


@_routes("/tickets/{ref}/resume", ["POST"])
def resume_transfer(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.resume(ref, payload)


@_routes("/tickets/{ref}/drawing", ["POST"])
def submit_drawing(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.submit_drawing(ref, payload)


@_routes("/tickets/{ref}/drawings", ["POST"])
def submit_drawing_alias(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.submit_drawing(ref, payload)


@_routes("/tickets/{ref}/scan", ["POST"])
def scan_drawing(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    payload = dict(payload or {})
    payload.setdefault("scan", True)
    return handover_service.submit_drawing(ref, payload)


@_routes("/tickets/{ref}/verify-match", ["POST"])
def verify_match(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.verify_match(ref, payload)


@_routes("/tickets/{ref}/match", ["POST"])
def match_code(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.verify_match(ref, payload)


@_routes("/tickets/{ref}/resolve-formal", ["POST"])
def resolve_formal(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.resolve_formal(ref, payload)


@_routes("/tickets/{ref}/resolve", ["POST"])
def resolve_formal_alias(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.resolve_formal(ref, payload)


@_routes("/tickets/{ref}/complete-archive", ["POST"])
def complete_photo_archive(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.complete_archive(ref, payload)


@_routes("/tickets/{ref}/archive", ["POST"])
def complete_photo_archive_alias(ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return handover_service.complete_archive(ref, payload)
