"""Privacy-balanced AI usage report endpoints."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from threading import Lock

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from ..ai_reports import VALID_RANGES, build_report_payload
from ..database import get_db
from ..deepseek_client import (
    DeepSeekError,
    chat_about_report,
    configured_base_url,
    environment_value,
    generate_report,
    model_catalog,
    provider_key,
    provider_origin,
)
from ..durations import format_duration

router = APIRouter(prefix="/ai-report", tags=["AI Report"])
VALID_DETAIL_LEVELS = {"concise", "standard", "detailed"}
PAYLOAD_VERSION = 2
# A fixed lock pool prevents duplicate in-flight calls without unbounded state.
_GENERATION_LOCKS = tuple(Lock() for _ in range(64))


class ReportRequest(BaseModel):
    report_range: str = Field(alias="range")
    detail_level: str = Field(default="standard", alias="detail")
    model: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("消息不能为空")
        return stripped


def _validate_range(value: str) -> str:
    if value not in VALID_RANGES:
        raise HTTPException(status_code=422, detail="不支持的报告范围")
    return value


def _validate_detail(value: str) -> str:
    if value not in VALID_DETAIL_LEVELS:
        raise HTTPException(status_code=422, detail="不支持的报告详细程度")
    return value


def _select_model(value: str | None, base_url: str) -> str:
    default, models = model_catalog(base_url)
    if value is None:
        return default
    if value not in models:
        raise HTTPException(status_code=422, detail="当前接口未配置此模型")
    return value



def _archived_models() -> set[str]:
    with get_db().connect() as conn:
        return {row["model"] for row in conn.execute(
            "SELECT DISTINCT model FROM ai_reports WHERE provider_key = ''"
        )}

def _cached(
    report_range: str, detail: str, model: str, provider: str, payload_hash: str | None = None
) -> dict | None:
    with get_db().connect() as conn:
        if payload_hash is None:
            row = conn.execute(
                """SELECT * FROM ai_reports WHERE report_range=? AND detail_level=? AND model=?
                   AND (provider_key=? OR provider_key='')
                   ORDER BY (provider_key=?) DESC, generated_at DESC,id DESC LIMIT 1""",
                (report_range, detail, model, provider, provider),
            ).fetchone()
        else:
            row = conn.execute(
                """SELECT * FROM ai_reports WHERE report_range=? AND detail_level=? AND model=?
                   AND provider_key=? AND payload_version=? AND payload_hash=?""",
                (report_range, detail, model, provider, PAYLOAD_VERSION, payload_hash),
            ).fetchone()
    return dict(row) if row else None


@router.get("/status")
def report_status():
    base_url = configured_base_url()
    default, models = model_catalog(base_url)
    provider = provider_key(base_url)
    ranges_by_detail = {}
    for value in sorted(VALID_RANGES):
        ranges_by_detail[value] = {}
        for detail in sorted(VALID_DETAIL_LEVELS):
            row = _cached(value, detail, default, provider)
            ranges_by_detail[value][detail] = row["generated_at"] if row else None
    return {"data": {
        "available": bool(environment_value("DEEPSEEK_API_KEY")),
        "model": default,
        "default_model": default,
        "models": [{"id": key, "label": label} for key, label in models.items()],
        "archived_models": sorted(_archived_models() - models.keys()),
        "endpoint": provider_origin(base_url),
        "cached_ranges": {key: detail["standard"] for key, detail in ranges_by_detail.items()},
        "cached_ranges_by_detail": ranges_by_detail,
    }}


@router.get("/preview")
def preview_report(report_range: str = Query(default="today", alias="range"), model: str | None = None):
    base_url = configured_base_url()
    return {
        "data": build_report_payload(_validate_range(report_range)),
        "model": _select_model(model, base_url),
        "endpoint": provider_origin(base_url),
    }


@router.get("")
def get_report(
    report_range: str = Query(default="today", alias="range"),
    detail_level: str = Query(default="standard", alias="detail"),
    model: str | None = None,
):
    base_url = configured_base_url()
    value = _validate_range(report_range)
    detail = _validate_detail(detail_level)
    selected = model if model and model in _archived_models() else _select_model(model, base_url)
    return {"data": _cached(value, detail, selected, provider_key(base_url))}


def _report_markdown(payload: dict, content: str) -> str:
    current = payload["current"]
    active = format_duration(current["active_seconds"])
    idle = format_duration(current.get("idle_seconds", 0))
    return f"**已记录活跃 {active} · 已记录空闲 {idle}**\n\n{content}"


@router.post("/generate")
def create_report(request: ReportRequest):
    value = _validate_range(request.report_range)
    detail = _validate_detail(request.detail_level)
    base_url = configured_base_url()
    model = _select_model(request.model, base_url)
    provider = provider_key(base_url)
    payload = build_report_payload(value)
    key = (value, detail, model, provider, payload["payload_hash"])
    lock = _GENERATION_LOCKS[hash(key) % len(_GENERATION_LOCKS)]
    with lock:
        existing = _cached(*key)
        if existing:
            return {"data": {**existing, "cached": True}}
        try:
            generated = generate_report(payload, detail_level=detail, model=model, base_url=base_url)
        except DeepSeekError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        usage = generated["usage"]
        try:
            with get_db().connect() as conn:
                conn.execute(
                    """INSERT INTO ai_reports(
                       report_range,detail_level,range_start,range_end,model,generated_at,
                       payload_hash,report_markdown,prompt_tokens,completion_tokens,
                       provider_key,payload_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (value, detail, payload["range_start"], payload["range_end"], model,
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S"), payload["payload_hash"],
                     _report_markdown(payload, generated["content"]), usage["prompt_tokens"],
                     usage["completion_tokens"], provider, PAYLOAD_VERSION),
                )
        except sqlite3.IntegrityError:
            winner = _cached(*key)
            if winner is None:
                raise
            return {"data": {**winner, "cached": True}}
        return {"data": {**_cached(*key), "cached": False}}


def _get_report_or_404(report_id: int) -> dict:
    """Get a report by id, or raise 404."""
    with get_db().connect() as conn:
        row = conn.execute("SELECT * FROM ai_reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="报告不存在")
    return dict(row)


def _load_chat_history(report_id: int) -> list[dict[str, str]]:
    """Load all chat messages for a report, ordered by creation time."""
    with get_db().connect() as conn:
        rows = conn.execute(
            "SELECT role, content FROM ai_chat_messages WHERE report_id = ? ORDER BY id ASC",
            (report_id,),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in rows]


@router.get("/{report_id}/chat")
def get_chat_messages(report_id: int):
    _get_report_or_404(report_id)
    return {"data": {"messages": _load_chat_history(report_id)}}


@router.post("/{report_id}/chat")
def send_chat_message(report_id: int, request: ChatRequest):
    report = _get_report_or_404(report_id)
    base_url = configured_base_url()
    if not report["provider_key"]:
        raise HTTPException(status_code=409, detail="历史报告未记录生成接口，请生成新报告后追问")
    if report["provider_key"] != provider_key(base_url):
        raise HTTPException(status_code=409, detail="当前接口与此报告的生成接口不同")
    history = _load_chat_history(report_id)
    report_text = report.get("report_markdown", "")

    try:
        result = chat_about_report(
            report_text=report_text,
            user_message=request.message,
            history=history,
            model=report["model"],
            base_url=base_url,
        )
    except DeepSeekError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    # Save both messages atomically
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usage = result["usage"]
    with get_db().connect() as conn:
        conn.execute(
            """INSERT INTO ai_chat_messages(report_id, role, content, created_at)
               VALUES (?, 'user', ?, ?)""",
            (report_id, request.message, created_at),
        )
        conn.execute(
            """INSERT INTO ai_chat_messages(report_id, role, content, created_at,
               prompt_tokens, completion_tokens)
               VALUES (?, 'assistant', ?, ?, ?, ?)""",
            (report_id, result["content"], created_at,
             usage["prompt_tokens"], usage["completion_tokens"]),
        )

    return {
        "data": {
            "user_message": request.message,
            "assistant_reply": result["content"],
            "created_at": created_at,
        }
    }


@router.delete("/{report_id}/chat")
def clear_chat_messages(report_id: int):
    _get_report_or_404(report_id)
    with get_db().connect() as conn:
        deleted = conn.execute(
            "DELETE FROM ai_chat_messages WHERE report_id = ?", (report_id,)
        ).rowcount
    return {"data": {"deleted": deleted}}
