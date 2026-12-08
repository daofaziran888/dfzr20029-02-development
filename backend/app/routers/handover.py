"""交接名单接口：领取快照、分段取数、完成旧名单、撤销并在同一交接号下重新确认。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.services.handover import HandoverError, handover_service
from app.schemas import HandoverClaimPayload, HandoverTransitionPayload, HandoverVerifyPayload

router = APIRouter(prefix="/api", tags=["交接名单"])


def _raise(error: HandoverError) -> None:
    raise HTTPException(status_code=error.status_code, detail=str(error))


@router.post("/{module}/handover/claims")
def claim_handover(module: str, payload: HandoverClaimPayload) -> dict:
    try:
        return handover_service.claim(
            module,
            payload.spec.model_dump() if payload.spec is not None else None,
            claimer=payload.claimer,
            note=payload.note,
        )
    except HandoverError as exc:
        _raise(exc)


@router.get("/{module}/handover/{handover_no}")
def get_handover(module: str, handover_no: str) -> dict:
    try:
        view = handover_service.view(handover_no)
    except HandoverError as exc:
        _raise(exc)
    if view["module"] != module:
        raise HTTPException(status_code=404, detail=f"交接号 {handover_no} 不属于模块 {module}")
    return view


@router.get("/handover/{handover_no}")
def get_handover_by_no(handover_no: str) -> dict:
    """下游只持有交接号时的查询入口（点名系统按交接号核对）。"""
    try:
        return handover_service.view(handover_no)
    except HandoverError as exc:
        _raise(exc)


@router.post("/{module}/handover/{handover_no}/complete")
def complete_handover(module: str, handover_no: str, payload: HandoverTransitionPayload) -> dict:
    try:
        view = handover_service.complete(handover_no, note=payload.note)
    except HandoverError as exc:
        _raise(exc)
    if view["module"] != module:
        raise HTTPException(status_code=404, detail=f"交接号 {handover_no} 不属于模块 {module}")
    return view


@router.post("/{module}/handover/{handover_no}/revoke")
def revoke_and_reconfirm(
    module: str, handover_no: str, payload: HandoverTransitionPayload
) -> dict:
    try:
        view = handover_service.revoke_and_reconfirm(
            handover_no,
            payload.spec.model_dump() if payload.spec is not None else None,
            claimer=payload.claimer,
            note=payload.note,
        )
    except HandoverError as exc:
        _raise(exc)
    if view["module"] != module:
        raise HTTPException(status_code=404, detail=f"交接号 {handover_no} 不属于模块 {module}")
    return view


@router.get("/{module}/handover/{handover_no}/revisions/{rev}/segments/{seq}")
def handover_segment(
    module: str, handover_no: str, rev: int, seq: int, size: int = 100
) -> dict:
    try:
        result = handover_service.segment(handover_no, rev, seq, size)
        revision = handover_service.get_revision(handover_no, rev)
    except HandoverError as exc:
        _raise(exc)
    if revision["module"] != module:
        raise HTTPException(status_code=404, detail=f"交接号 {handover_no} 不属于模块 {module}")
    return result


@router.get("/{module}/handover/{handover_no}/revisions/{rev}/csv")
def handover_csv(module: str, handover_no: str, rev: int) -> Response:
    try:
        columns, csv_text, payload = handover_service.csv(handover_no, rev)
    except HandoverError as exc:
        _raise(exc)
    if payload["module"] != module:
        raise HTTPException(status_code=404, detail=f"交接号 {handover_no} 不属于模块 {module}")
    filename = f"{module}-{handover_no}-r{rev}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Handover-No": handover_no,
            "X-Handover-Rev": str(rev),
            "X-Manifest-SHA256": payload["content_hash"],
            "X-Manifest-Total": str(payload["total"]),
        },
    )


@router.post("/{module}/handover/{handover_no}/revisions/{rev}/verify")
def verify_handover_csv(module: str, handover_no: str, rev: int, payload: HandoverVerifyPayload) -> dict:
    try:
        result = handover_service.verify_csv(handover_no, rev, payload.csv)
        revision = handover_service.get_revision(handover_no, rev)
    except HandoverError as exc:
        _raise(exc)
    if revision["module"] != module:
        raise HTTPException(status_code=404, detail=f"交接号 {handover_no} 不属于模块 {module}")
    return result
