"""CSV 序列化的唯一出口：列表导出与交接名单共用同一套列序和转义规则。

列序固定为 ``id`` + 模块 ``LIST_FIELDS`` + ``status``，任何分段、续取、
交接快照都必须复用这里的 ``export_columns`` / ``csv_cell`` / ``render_csv``，
保证中断后重新取数时与已有 CSV 的表头列序、编号排列完全兼容。
"""
from __future__ import annotations

import csv
import io
from typing import Any, Iterable

# UTF-8 BOM（U+FEFF），让 Excel 正确识别中文编码。
CSV_BOM = "﻿"
# 与历史导出保持一致：以公式触发字符开头的单元格加前导单引号，防止表格软件执行公式。
_FORMULA_PREFIXES = ("=", "+", "-", "@")


def export_columns(list_fields: Iterable[str]) -> list[str]:
    """导出 CSV 的固定列序：编号、业务字段、当前状态。"""
    return ["id", *list(list_fields), "status"]


def csv_cell(value: Any) -> Any:
    """把一个单元格值转换成 csv.writer 可写的形式，保留历史的公式防护。"""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return value


def render_csv(
    columns: list[str],
    rows: Iterable[dict[str, Any]],
    *,
    bom: bool = True,
    lineterminator: str = "\n",
) -> str:
    """按给定列序渲染完整 CSV 文本（表头 + 数据行）。"""
    output = io.StringIO()
    if bom:
        output.write(CSV_BOM)
    writer = csv.writer(output, lineterminator=lineterminator)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([csv_cell(row.get(column, "")) for column in columns])
    return output.getvalue()


def parse_csv_text(raw: str) -> tuple[list[str], list[list[str]]]:
    """解析上传/回读的 CSV，去掉可选 BOM，返回表头与数据行（字符串）。"""
    if raw.startswith(CSV_BOM):
        raw = raw[1:]
    reader = csv.reader(io.StringIO(raw))
    rows = list(reader)
    if not rows:
        return [], []
    return rows[0], rows[1:]
