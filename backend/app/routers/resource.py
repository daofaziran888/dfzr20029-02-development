"""统一资源接口：查询、导出、分段续取、登记和动作按模块 key 分派到领域服务。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.csv_support import export_columns, render_csv
from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for
from app.services.base import spec_from_params

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


def _query_spec(service, request: Request, keyword: str | None, status: str | None):
    return spec_from_params(
        service.LIST_FIELDS,
        dict(request.query_params),
        keyword=keyword,
        status=status,
    )


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    spec = _query_spec(service, request, keyword, status)
    # 只做一次全集筛选：total、当前页和状态计数都来自同一份有序结果，
    # 并发改条件时由前端按请求代际丢弃旧响应，后端每个请求各自自洽。
    rows = service.query_rows(spec)
    total = len(rows)
    start = (page - 1) * size
    page_rows = rows[start:start + size]
    return PageResult(
        items=page_rows,
        total=total,
        page=page,
        size=size,
        summary=service.status_summary(rows),
    )


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    spec = _query_spec(service, request, keyword, status)
    rows = service.query_rows(spec)
    columns = export_columns(service.LIST_FIELDS)
    csv_text = render_csv(columns, rows)
    return StreamingResponse(
        iter([csv_text]), media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{module}.csv"',
            "X-Export-Total": str(len(rows)),
            "X-Query-Fingerprint": spec.fingerprint(),
        },
    )


@router.get("/{module}/export/segments")
def export_segments(
    module: str,
    request: Request,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """断点续取的分段导出：按编号升序返回 ``id > after_id`` 的一段 JSON 行。

    客户端首次取 ``after_id=0`` 并先写表头；中断后用已落盘 CSV 的最后一个
    编号作为 ``after_id`` 继续，列序始终由 ``columns`` 给出，保证与已有 CSV 兼容。
    """
    service = require_service(module)
    spec = _query_spec(service, request, keyword, status)
    rows = service.query_rows(spec)
    candidates = [row for row in rows if int(row.get("id", 0) or 0) > after_id]
    chunk = candidates[:limit]
    next_after_id = int(chunk[-1]["id"]) if chunk else after_id
    return {
        "columns": export_columns(service.LIST_FIELDS),
        "total": len(rows),
        "after_id": after_id,
        "next_after_id": next_after_id,
        "limit": limit,
        "has_more": len(candidates) > len(chunk),
        "items": chunk,
    }


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(entry_id, payload.action.strip())
    return ActionResult(ok=entry is not None, message=message, entry=entry)
