"""Privacy-balanced AI usage report endpoints."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ..ai_reports import VALID_RANGES, build_report_payload
from ..database import get_db
from ..deepseek_client import DeepSeekError, environment_value, generate_report

router = APIRouter(prefix="/ai-report", tags=["AI Report"])
VALID_DETAIL_LEVELS = {"concise", "standard", "detailed"}


class ReportRequest(BaseModel):
    report_range: str = Field(alias="range")
    detail_level: str = Field(default="standard", alias="detail")


def _validate_range(value: str) -> str:
    if value not in VALID_RANGES:
        raise HTTPException(status_code=422, detail="不支持的报告范围")
    return value


def _validate_detail(value: str) -> str:
    if value not in VALID_DETAIL_LEVELS:
        raise HTTPException(status_code=422, detail="不支持的报告详细程度")
    return value


def _cached(
    report_range: str, detail_level: str = "standard", payload_hash: str | None = None
) -> dict | None:
    conditions = ["report_range = ?", "detail_level = ?"]
    params: list[str] = [report_range, detail_level]
    if payload_hash:
        conditions.append("payload_hash = ?")
        params.append(payload_hash)
    with get_db().connect() as conn:
        row = conn.execute(
            f"SELECT * FROM ai_reports WHERE {' AND '.join(conditions)} "
            "ORDER BY generated_at DESC, id DESC LIMIT 1",
            params,
        ).fetchone()
    return dict(row) if row else None


@router.get("/status")
def report_status():
    ranges = {}
    ranges_by_detail = {}
    for value in sorted(VALID_RANGES):
        ranges_by_detail[value] = {}
        for detail in sorted(VALID_DETAIL_LEVELS):
            row = _cached(value, detail)
            ranges_by_detail[value][detail] = row["generated_at"] if row else None
        ranges[value] = ranges_by_detail[value]["standard"]
    return {
        "data": {
            "available": bool(environment_value("DEEPSEEK_API_KEY")),
            "model": environment_value("DEEPSEEK_MODEL", "deepseek-v4-flash"),
            "cached_ranges": ranges,
            "cached_ranges_by_detail": ranges_by_detail,
        }
    }


@router.get("/preview")
def preview_report(report_range: str = Query(default="today", alias="range")):
    return {"data": build_report_payload(_validate_range(report_range))}


@router.get("")
def get_report(
    report_range: str = Query(default="today", alias="range"),
    detail_level: str = Query(default="standard", alias="detail"),
):
    value = _validate_range(report_range)
    detail = _validate_detail(detail_level)
    return {"data": _cached(value, detail)}


@router.post("/generate")
def create_report(request: ReportRequest):
    value = _validate_range(request.report_range)
    detail = _validate_detail(request.detail_level)
    payload = build_report_payload(value)
    existing = _cached(value, detail, payload["payload_hash"])
    if existing:
        existing["cached"] = True
        return {"data": existing}
    try:
        generated = generate_report(payload, detail_level=detail)
    except DeepSeekError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usage = generated["usage"]
    try:
        with get_db().connect() as conn:
            cursor = conn.execute(
                """INSERT INTO ai_reports(
                   report_range,detail_level,range_start,range_end,model,generated_at,
                   payload_hash,report_markdown,prompt_tokens,completion_tokens)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    value, detail, payload["range_start"], payload["range_end"],
                    generated["model"], generated_at, payload["payload_hash"],
                    generated["content"], usage["prompt_tokens"], usage["completion_tokens"],
                ),
            )
            report_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        winner = _cached(value, detail, payload["payload_hash"])
        if winner is None:
            raise
        winner["cached"] = True
        return {"data": winner}
    result = _cached(value, detail, payload["payload_hash"])
    result.update({"id": report_id, "cached": False})
    return {"data": result}
