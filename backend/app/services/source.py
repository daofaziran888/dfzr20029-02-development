"""信息源管理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SourceService(BaseModuleService):
    MODULE = "source"
    ENTITY = "信息源"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["源名称", "源类型", "URL", "采集频率", "负责人", "是否启用", "备注"]
    REQUIRED_FIELDS = ["源名称", "源类型", "URL"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交信息源": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    # 已撤回的信息源离开交接点名范围；普通列表仍可按状态列看到它。
    ROSTER_EXCLUDED_STATUSES = ["已撤回"]
