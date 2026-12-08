"""模块服务基类：共享查询、登记、动作和统计骨架，业务差异留在各模块文件。"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.store import store


@dataclass(frozen=True)
class QuerySpec:
    """一次列表/导出/交接共用的筛选条件快照。

    筛选字段名来自模块的 ``LIST_FIELDS``，键顺序固定后可生成稳定指纹，
    保证“点击导出时的筛选范围”“列表当前页”“交接名单版本”引用同一份条件。
    """

    filters: dict[str, str]
    keyword: str = ""
    status: str = ""

    def canonical(self) -> dict[str, Any]:
        return {
            "filters": {key: value for key, value in sorted(self.filters.items()) if value},
            "keyword": self.keyword or "",
            "status": self.status or "",
        }

    def fingerprint(self) -> str:
        raw = json.dumps(self.canonical(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def to_params(self) -> dict[str, str]:
        """转成列表接口的 query 参数（不含分页）。"""
        params: dict[str, str] = {}
        for key, value in sorted(self.filters.items()):
            if value:
                params[key] = value
        if self.keyword:
            params["keyword"] = self.keyword
        if self.status:
            params["status"] = self.status
        return params


def spec_from_params(
    list_fields: list[str],
    query_params: dict[str, Any],
    *,
    keyword: str | None = None,
    status: str | None = None,
) -> QuerySpec:
    """从请求 query 参数构造 QuerySpec；只保留模块声明过的筛选字段。"""
    filters = {
        key: str(value).strip()
        for key, value in query_params.items()
        if key in list_fields and str(value).strip()
    }
    return QuerySpec(
        filters=filters,
        keyword=(keyword or "").strip(),
        status=(status or "").strip(),
    )


class BaseModuleService:
    MODULE = ""
    ENTITY = ""
    LIST_FIELDS: list[str] = []
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER: list[str] = []
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None
    # 交接名单的有效范围：进入“点名册”前排除这些终态（如信息源的「已撤回」）。
    # 普通列表/导出仍按筛选条件返回全部匹配行，状态列照常展示撤回记录。
    ROSTER_EXCLUDED_STATUSES: list[str] = []

    def query_rows(self, spec: QuerySpec) -> list[dict[str, Any]]:
        """按筛选条件返回全部匹配行，始终按编号升序（编号是分页/导出/交接的稳定游标）。"""
        rows = list(store.rows(self.MODULE))
        rows.sort(key=lambda row: int(row.get("id", 0) or 0))
        for field, expected in spec.filters.items():
            if field in self.LIST_FIELDS:
                needle = expected.casefold()
                rows = [
                    row for row in rows
                    if needle in str(row.get(field, "")).casefold()
                ]
        if spec.keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            needle = spec.keyword.casefold()
            rows = [row for row in rows if needle in str(row.get(field, "")).casefold()]
        if spec.status:
            rows = [row for row in rows if row.get("status") == spec.status]
        return rows

    def roster_rows(self, spec: QuerySpec) -> list[dict[str, Any]]:
        """交接名单实际采用的行集：筛选匹配且不在模块声明的排除终态中。"""
        rows = self.query_rows(spec)
        if self.ROSTER_EXCLUDED_STATUSES:
            excluded = set(self.ROSTER_EXCLUDED_STATUSES)
            rows = [row for row in rows if row.get("status") not in excluded]
        return rows

    def status_summary(self, rows: list[dict[str, Any]]) -> dict[str, int]:
        """对当前筛选全集做状态计数（不是当前页），供列表顶部统计与图例使用。"""
        return {status: sum(1 for row in rows if row.get("status") == status) for status in self.STATUS_ORDER}

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        spec = QuerySpec(
            filters={k: str(v).strip() for k, v in (filters or {}).items() if str(v).strip()},
            keyword=(keyword or "").strip(),
            status=(status or "").strip(),
        )
        rows = self.query_rows(spec)
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, entry_id)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        hold = self.ACTION_HOLD
        if hold and action == hold['action']:
            field = hold['match_field']
            if not entry.get(field):
                return None, f"缺少{field}，无法核验"
            if any(row.get(field) == entry[field] and row['status'] == hold['source_status']
                   for row in store.rows(hold['source'])):
                return None, hold['message']
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    def domain_snapshot(self) -> dict[str, Any]:
        """返回本模块的状态统计与业务对象，供其他模块读取。"""
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
