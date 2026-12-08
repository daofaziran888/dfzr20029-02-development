"""交接名单服务：把一次导出领取变成“可证明对应一次真实名单”的交接协议。

设计要点
--------
* 领取（claim）时按当时的筛选条件冻结一个不可变版本（revision）：编号序列、
  列序、完整行快照与 CSV 指纹一起入库。之后源数据被撤回/新增，都不影响旧版本，
  因此已领取的旧名单可以完整交付，不会出现“半截旧名单 + 半截新名单”。
* 同一交接号（handover_no）下可以撤销领取并重新确认（revoke + reconfirm），
  产生下一版本，并给出相对上一版本的编号差异与下游核对有效性说明。
* 分段读取（segment）与 CSV 校验（verify）复用 ``app.csv_support`` 的列序，
  中断后按段/按游标重取时与已有 CSV 的表头和编号完全兼容。
"""
from __future__ import annotations

import hashlib
import json
import secrets
from contextlib import closing
from datetime import datetime
from typing import Any

from app.csv_support import csv_cell, export_columns, parse_csv_text, render_csv
from app.services import service_for
from app.services.base import QuerySpec
from app.store import store

SEGMENT_SIZE = 100


class HandoverError(Exception):
    """交接流程的业务错误；router 层映射成对应的 HTTP 状态。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hash_csv(columns: list[str], rows: list[dict[str, Any]]) -> str:
    text = render_csv(columns, rows)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _new_handover_no(db) -> str:
    date_part = datetime.now().strftime("%Y%m%d")
    for _ in range(10):
        no = f"HJ-{date_part}-{secrets.token_hex(2).upper()}"
        exists = db.execute(
            "SELECT 1 FROM handover_revisions WHERE handover_no=? LIMIT 1", (no,)
        ).fetchone()
        if not exists:
            return no
    raise HandoverError("交接号生成冲突，请重试", 500)


def _load_revision(db, handover_no: str, rev: int) -> dict[str, Any]:
    row = db.execute(
        "SELECT payload FROM handover_revisions WHERE handover_no=? AND rev=?",
        (handover_no, rev),
    ).fetchone()
    if row is None:
        raise HandoverError(f"交接号 {handover_no} 不存在第 {rev} 版名单", 404)
    return json.loads(row[0])


def _load_all(db, handover_no: str) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT payload FROM handover_revisions WHERE handover_no=? ORDER BY rev",
        (handover_no,),
    ).fetchall()
    if not rows:
        raise HandoverError(f"交接号 {handover_no} 不存在", 404)
    return [json.loads(row[0]) for row in rows]


def _save_revision(db, payload: dict[str, Any]) -> None:
    db.execute(
        "INSERT INTO handover_revisions (handover_no, rev, payload, created_at) VALUES (?,?,?,?)",
        (
            payload["handover_no"],
            payload["rev"],
            json.dumps(payload, ensure_ascii=False),
            payload["created_at"],
        ),
    )


def _update_revision(db, payload: dict[str, Any]) -> None:
    db.execute(
        "UPDATE handover_revisions SET payload=? WHERE handover_no=? AND rev=?",
        (json.dumps(payload, ensure_ascii=False), payload["handover_no"], payload["rev"]),
    )


def _spec_from_dict(module: str, raw: dict[str, Any] | None) -> QuerySpec:
    service = service_for(module)
    if service is None:
        raise HandoverError(f"未知业务模块：{module}", 404)
    raw = raw or {}
    fields = raw.get("filters") or {}
    if not isinstance(fields, dict):
        raise HandoverError("spec.filters 必须是字段名到条件的对象")
    filters = {
        str(key): str(value).strip()
        for key, value in fields.items()
        if key in service.LIST_FIELDS and str(value).strip()
    }
    return QuerySpec(
        filters=filters,
        keyword=str(raw.get("keyword") or "").strip(),
        status=str(raw.get("status") or "").strip(),
    )


def _revision_summary(payload: dict[str, Any]) -> dict[str, Any]:
    total = int(payload["total"])
    return {
        "handover_no": payload["handover_no"],
        "rev": payload["rev"],
        "parent_rev": payload.get("parent_rev"),
        "module": payload["module"],
        "state": payload["state"],
        "claimer": payload.get("claimer"),
        "note": payload.get("note"),
        "created_at": payload["created_at"],
        "completed_at": payload.get("completed_at"),
        "superseded_at": payload.get("superseded_at"),
        "total": total,
        "ids": list(payload["ids"]),
        "columns": list(payload["columns"]),
        "fingerprint": payload["fingerprint"],
        "content_hash": payload["content_hash"],
        "segment_size": SEGMENT_SIZE,
        "segment_count": (total + SEGMENT_SIZE - 1) // SEGMENT_SIZE,
        "reconciliation": payload.get("reconciliation"),
    }


def _drift(payload: dict[str, Any]) -> dict[str, Any] | None:
    """把冻结版本的编号集合与该版本筛选条件的当前结果对比，报告范围漂移。"""
    service = service_for(payload["module"])
    if service is None:
        return None
    spec = QuerySpec(**payload["spec"])
    live_rows = service.roster_rows(spec)
    live_ids = [int(row["id"]) for row in live_rows]
    live_by_id = {int(row["id"]): row for row in live_rows}
    frozen_ids = [int(i) for i in payload["ids"]]
    frozen_set = set(frozen_ids)
    live_set = set(live_ids)
    added = [i for i in live_ids if i not in frozen_set]
    removed = [i for i in frozen_ids if i not in live_set]
    if not added and not removed:
        return {"conflict": False, "live_total": len(live_ids), "added_ids": [], "removed_ids": []}
    old_by_id = {int(row["id"]): row for row in payload.get("rows", [])}
    return {
        "conflict": True,
        "frozen_total": len(frozen_ids),
        "live_total": len(live_ids),
        "added_ids": added,
        "removed_ids": removed,
        "added_items": [
            {"id": i, "name": live_by_id[i].get(service.LIST_FIELDS[0], ""),
             "status": live_by_id[i].get("status", "")}
            for i in added
        ],
        "removed_items": [
            {"id": i, "name": old_by_id.get(i, {}).get(service.LIST_FIELDS[0], ""),
             "status": old_by_id.get(i, {}).get("status", "")}
            for i in removed
        ],
    }


def build_reconciliation(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """计算两个版本之间的编号差异，并生成下游点名所需的核对有效性交代。"""
    old_ids = [int(i) for i in old["ids"]]
    new_ids = [int(i) for i in new["ids"]]
    old_set, new_set = set(old_ids), set(new_ids)
    old_by_id = {int(row["id"]): row for row in old.get("rows", [])}
    new_by_id = {int(row["id"]): row for row in new.get("rows", [])}

    retained = [i for i in old_ids if i in new_set]
    removed = [i for i in old_ids if i not in new_set]
    added = [i for i in new_ids if i not in old_set]

    items: list[dict[str, Any]] = []
    for i in old_ids:
        if i in new_set:
            items.append({"id": i, "change": "retained", "downstream": "prior_check_valid"})
        else:
            row = old_by_id.get(i, {})
            items.append({
                "id": i,
                "change": "removed",
                "downstream": "prior_check_invalidated",
                "old_status": row.get("status", ""),
                "name": row.get(old["columns"][1], ""),
            })
    for i in added:
        row = new_by_id.get(i, {})
        items.append({
            "id": i,
            "change": "added",
            "downstream": "pending_check",
            "new_status": row.get("status", ""),
            "name": row.get(new["columns"][1], ""),
        })

    removed_text = "、".join(str(i) for i in removed) or "无"
    added_text = "、".join(str(i) for i in added) or "无"
    if removed or added:
        notice = (
            f"交接号 {old['handover_no']} 已撤销第 {old['rev']} 版领取，"
            f"并在同一交接号下重新确认第 {new['rev']} 版完整名单，第 {new['rev']} 版为当前唯一有效名单。"
            f"旧版 {len(old_ids)} 个编号中，{len(retained)} 个仍在新版范围内，"
            f"下游此前对这些编号的点名核对继续有效；"
            f"{len(removed)} 个编号（{removed_text}）已离开筛选范围（撤回或条件变化），"
            f"此前对它们的核对自第 {new['rev']} 版起失效，须从点名册移除并登记；"
            f"{len(added)} 个新编号（{added_text}）进入范围，须补做核对。"
            "严禁把新旧两次名单各取一半拼接使用。"
        )
    else:
        notice = (
            f"交接号 {old['handover_no']} 重新确认了第 {new['rev']} 版名单，"
            f"编号范围与第 {old['rev']} 版完全一致（{len(retained)} 个编号），"
            "下游此前的全部点名核对继续有效，无需调整点名册。"
        )

    return {
        "handover_no": old["handover_no"],
        "from_rev": old["rev"],
        "to_rev": new["rev"],
        "old_total": len(old_ids),
        "new_total": len(new_ids),
        "retained_ids": retained,
        "removed_ids": removed,
        "added_ids": added,
        "items": items,
        "downstream": {
            "current_rev": new["rev"],
            "valid_ids": retained,
            "invalidated_ids": removed,
            "new_pending_ids": added,
            "notice": notice,
            "rule": "仍在新版本范围内的旧编号，其此前核对继续有效；被移除编号的旧核对失效；新增编号待核对。不得拼接新旧名单。",
        },
    }


class HandoverService:
    def claim(
        self,
        module: str,
        spec_raw: dict[str, Any] | None = None,
        *,
        claimer: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        service = service_for(module)
        if service is None:
            raise HandoverError(f"未知业务模块：{module}", 404)
        spec = _spec_from_dict(module, spec_raw)
        rows = service.roster_rows(spec)
        columns = export_columns(service.LIST_FIELDS)
        ids = [int(row["id"]) for row in rows]
        created_at = _now()
        with closing(store.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            handover_no = _new_handover_no(db)
            payload = {
                "handover_no": handover_no,
                "rev": 1,
                "parent_rev": None,
                "module": module,
                "spec": spec.canonical(),
                "fingerprint": spec.fingerprint(),
                "columns": columns,
                "created_at": created_at,
                "claimer": (claimer or "值班员").strip() or "值班员",
                "note": (note or "").strip(),
                "state": "claimed",
                "completed_at": None,
                "superseded_at": None,
                "total": len(ids),
                "ids": ids,
                "content_hash": _hash_csv(columns, rows),
                "rows": rows,
                "reconciliation": None,
            }
            _save_revision(db, payload)
            db.commit()
        return self.view(handover_no)

    def view(self, handover_no: str) -> dict[str, Any]:
        with closing(store.connect()) as db:
            revisions = _load_all(db, handover_no)
        latest = revisions[-1]
        return {
            "handover_no": handover_no,
            "module": latest["module"],
            "state": latest["state"],
            "current_rev": latest["rev"],
            "revisions": [_revision_summary(item) for item in revisions],
            "current": _revision_summary(latest),
            "drift": _drift(latest),
            "reconciliation": latest.get("reconciliation"),
        }

    def complete(
        self, handover_no: str, *, note: str | None = None
    ) -> dict[str, Any]:
        with closing(store.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            revisions = _load_all(db, handover_no)
            latest = revisions[-1]
            if latest["state"] == "completed":
                db.commit()
                return self.view(handover_no)
            if latest["state"] != "claimed":
                raise HandoverError(
                    f"当前第 {latest['rev']} 版状态为 {latest['state']}，不能完成旧名单；"
                    "请在同一交接号下撤销领取并重新确认",
                    409,
                )
            latest["state"] = "completed"
            latest["completed_at"] = _now()
            if note:
                latest["note"] = note.strip()
            _update_revision(db, latest)
            db.commit()
        return self.view(handover_no)

    def revoke_and_reconfirm(
        self,
        handover_no: str,
        spec_raw: dict[str, Any] | None = None,
        *,
        claimer: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        with closing(store.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            revisions = _load_all(db, handover_no)
            old = revisions[-1]
            if old["state"] == "completed":
                raise HandoverError(
                    f"第 {old['rev']} 版旧名单已完成交付，不能撤销；如需更新名单请新建交接号",
                    409,
                )
            if old["state"] != "claimed":
                raise HandoverError(f"当前版本状态为 {old['state']}，无法再次撤销", 409)

            old["state"] = "superseded"
            old["superseded_at"] = _now()
            old["supersede_note"] = (note or "").strip()
            _update_revision(db, old)

            spec = _spec_from_dict(old["module"], spec_raw) if spec_raw is not None else QuerySpec(**old["spec"])
            service = service_for(old["module"])
            assert service is not None
            rows = service.roster_rows(spec)
            columns = list(old["columns"])
            # 列序以模块当前配置为准但保持与旧版一致的结构；若模块字段变化，仍用统一列序渲染。
            columns = export_columns(service.LIST_FIELDS)
            ids = [int(row["id"]) for row in rows]
            new_rev = old["rev"] + 1
            new_payload = {
                "handover_no": handover_no,
                "rev": new_rev,
                "parent_rev": old["rev"],
                "module": old["module"],
                "spec": spec.canonical(),
                "fingerprint": spec.fingerprint(),
                "columns": columns,
                "created_at": _now(),
                "claimer": (claimer or old.get("claimer") or "值班员").strip() or "值班员",
                "note": (note or "").strip(),
                "state": "claimed",
                "completed_at": None,
                "superseded_at": None,
                "total": len(ids),
                "ids": ids,
                "content_hash": _hash_csv(columns, rows),
                "rows": rows,
                "reconciliation": None,
            }
            reconciliation = build_reconciliation(old, new_payload)
            new_payload["reconciliation"] = reconciliation
            _save_revision(db, new_payload)
            db.commit()
        return self.view(handover_no)

    def get_revision(self, handover_no: str, rev: int) -> dict[str, Any]:
        with closing(store.connect()) as db:
            return _load_revision(db, handover_no, rev)

    def segment(
        self, handover_no: str, rev: int, seq: int, size: int = SEGMENT_SIZE
    ) -> dict[str, Any]:
        if seq < 0:
            raise HandoverError("段序号不能为负", 400)
        size = max(1, min(int(size), 500))
        payload = self.get_revision(handover_no, rev)
        rows = payload.get("rows", [])
        segment_count = (len(rows) + size - 1) // size
        if seq >= segment_count:
            raise HandoverError(f"第 {seq} 段不存在（共 {segment_count} 段）", 404)
        start = seq * size
        chunk = rows[start:start + size]
        return {
            "handover_no": handover_no,
            "rev": rev,
            "seq": seq,
            "size": size,
            "segment_count": segment_count,
            "columns": list(payload["columns"]),
            "total": len(rows),
            "start_id": int(chunk[0]["id"]) if chunk else None,
            "end_id": int(chunk[-1]["id"]) if chunk else None,
            "next_seq": seq + 1 if seq + 1 < segment_count else None,
            "rows": chunk,
            "content_hash": payload["content_hash"],
        }

    def csv(self, handover_no: str, rev: int) -> tuple[list[str], str, dict[str, Any]]:
        payload = self.get_revision(handover_no, rev)
        columns = list(payload["columns"])
        return columns, render_csv(columns, payload.get("rows", [])), payload

    def verify_csv(self, handover_no: str, rev: int, raw_csv: str) -> dict[str, Any]:
        payload = self.get_revision(handover_no, rev)
        columns = list(payload["columns"])
        header, data_rows = parse_csv_text(raw_csv)
        expected_ids = [int(i) for i in payload["ids"]]

        parsed_ids: list[int] = []
        id_errors: list[str] = []
        for index, row in enumerate(data_rows):
            if len(row) != len(columns):
                id_errors.append(f"第 {index + 2} 行列数 {len(row)} 与表头 {len(columns)} 不一致")
                continue
            try:
                parsed_ids.append(int(str(row[0]).lstrip("'")))
            except ValueError:
                id_errors.append(f"第 {index + 2} 行编号不是整数：{row[0]!r}")

        unique_ids = set(parsed_ids)
        duplicate_ids = sorted({i for i in parsed_ids if parsed_ids.count(i) > 1})
        missing_ids = [i for i in expected_ids if i not in unique_ids]
        extra_ids = [i for i in parsed_ids if i not in set(expected_ids)]
        sequence_ok = parsed_ids == expected_ids
        header_ok = header == columns

        cell_mismatches: list[dict[str, Any]] = []
        expected_rows = payload.get("rows", [])
        for index, (expected_row, actual) in enumerate(zip(expected_rows, data_rows)):
            expected_cells = [str(csv_cell(expected_row.get(column, ""))) for column in columns]
            if expected_cells != actual:
                cell_mismatches.append({"row_index": index, "id": expected_row.get("id")})
                if len(cell_mismatches) >= 10:
                    break

        ok = (
            header_ok
            and sequence_ok
            and not duplicate_ids
            and not missing_ids
            and not extra_ids
            and not cell_mismatches
            and len(data_rows) == len(expected_rows)
            and not id_errors
        )
        return {
            "ok": ok,
            "handover_no": handover_no,
            "rev": rev,
            "expected_columns": columns,
            "actual_header": header,
            "header_order_ok": header_ok,
            "expected_total": len(expected_ids),
            "actual_rows": len(data_rows),
            "id_sequence_ok": sequence_ok,
            "duplicate_ids": duplicate_ids,
            "missing_ids": missing_ids,
            "extra_ids": extra_ids,
            "cell_mismatch_count": len(cell_mismatches),
            "cell_mismatches": cell_mismatches,
            "parse_errors": id_errors,
            "content_hash": payload["content_hash"],
            "message": (
                "CSV 与交接名单版本完全一致：列序、编号序列和每个单元格均匹配，可作为真实可复核名单。"
                if ok
                else "CSV 与交接名单版本不一致，请按交接号重新领取或重新确认名单。"
            ),
        }


handover_service = HandoverService()
