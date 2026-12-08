"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20
    # 当前筛选全集的状态计数（不是当前页），供列表统计卡片与图例使用。
    summary: dict[str, int] = Field(default_factory=dict)


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class QuerySpecPayload(BaseModel):
    """交接领取/重新确认时携带的筛选条件；缺省表示默认筛选（全部）。"""

    filters: dict[str, str] = Field(default_factory=dict)
    keyword: str | None = None
    status: str | None = None


class HandoverClaimPayload(BaseModel):
    spec: QuerySpecPayload | None = None
    claimer: str | None = None
    note: str | None = None


class HandoverTransitionPayload(BaseModel):
    claimer: str | None = None
    note: str | None = None
    # 撤销后重新确认时可携带更新后的条件；缺省沿用该交接号当前版本的条件。
    spec: QuerySpecPayload | None = None


class HandoverVerifyPayload(BaseModel):
    csv: str = Field(default="")
