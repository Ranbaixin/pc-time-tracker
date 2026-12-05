"""Privacy-balanced local payloads for AI usage reports."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .collection import get_collection_quality
from .config import AppConfig
from .database import get_db
from .statistics import browser_timeline

VALID_RANGES = {"today", "yesterday", "yesterday_today", "recent_7_days", "recent_30_days", "all"}
SHELL_TITLES = {
    "", "无标题", "[no title]", "new tab", "新标签页", "开始",
    "文件资源管理器", "program manager", "windows input experience",
}


@dataclass(frozen=True)
class ReportBounds:
    current_start: datetime
    current_end: datetime
    comparison_start: datetime | None
    comparison_end: datetime | None


def report_bounds(report_range: str, now: datetime | None = None) -> ReportBounds:
    if report_range not in VALID_RANGES:
        raise ValueError(f"unsupported report range: {report_range}")
    current = now or datetime.now()
    today = current.replace(hour=0, minute=0, second=0, microsecond=0)
    if report_range == "today":
        elapsed = current - today
        previous = today - timedelta(days=1)
        return ReportBounds(today, current, previous, previous + elapsed)
    if report_range == "yesterday":
        yesterday = today - timedelta(days=1)
        return ReportBounds(yesterday, yesterday + timedelta(days=1),  # 昨天全天
                            yesterday - timedelta(days=1), yesterday)  # 对比前天全天
    if report_range == "yesterday_today":
        start = today - timedelta(days=1)
        prev7_start = start - timedelta(days=7)  # 对比:往前推 7 天(不含当前范围)
        prev7_end = start
        return ReportBounds(start, current, prev7_start, prev7_end)
    if report_range == "recent_7_days":
        start = today - timedelta(days=6)
        return ReportBounds(start, current, start - timedelta(days=7), start)
    if report_range == "recent_30_days":
        start = today - timedelta(days=29)
        return ReportBounds(start, current, start - timedelta(days=30), start)
    return ReportBounds(datetime(1970, 1, 1), current, None, None)


def sanitize_title(title: str) -> str:
    """Remove common secrets and application chrome from a window title."""
    text = title or ""
    text = re.sub(r"(?i)\b[A-Z]:\\(?:[^\\\r\n]+\\)+", "", text)
    text = re.sub(r"\\\\[^\\\s]+\\[^\s]+", "", text)
    text = re.sub(r"https?://\S+", "", text, flags=re.I)
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "", text)
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "", text)
    text = re.sub(r"\b\d{7,}\b", "", text)
    text = re.sub(r"\s*[和及]\s*另外\s*\d+\s*个页面", "", text, flags=re.I)
    for wrapper in (
        " - Google Chrome", " - Microsoft Edge", " — Mozilla Firefox",
        " - Visual Studio Code", " — Visual Studio Code", " - ChatGPT",
    ):
        text = text.replace(wrapper, "")
    text = re.sub(r"\s+", " ", text).strip(" -—|:·")
    if text.casefold() in SHELL_TITLES:
        return ""
    return text[:80].strip()


def _top(counter: Counter[str], limit: int = 10) -> list[dict[str, Any]]:
    return [{"name": name, "seconds": seconds} for name, seconds in counter.most_common(limit)]


def _aggregate(start: datetime, end: datetime, now: datetime) -> dict[str, Any]:
    apps: Counter[str] = Counter()
    categories: Counter[str] = Counter()
    sites: Counter[str] = Counter()
    daily: Counter[str] = Counter()
    active = idle = 0
    activities = set()
    for item in browser_timeline(start, end, now=now):
        seconds = item.duration_seconds
        if item.is_idle:
            idle += seconds
            continue
        active += seconds
        activities.add(item.activity_id)
        apps[item.process_name] += seconds
        if item.category:
            categories[item.category] += seconds
        if item.site_name:
            sites[item.site_name] += seconds
        cursor = item.start
        while cursor < item.end:
            next_day = (cursor + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            boundary = min(next_day, item.end)
            daily[cursor.strftime("%Y-%m-%d")] += int((boundary - cursor).total_seconds())
            cursor = boundary
    return {
        "active_seconds": active,
        "idle_seconds": idle,
        "window_switches": len(activities),
        "top_apps": _top(apps),
        "top_categories": _top(categories),
        "top_sites": _top(sites),
        "daily_active_seconds": dict(sorted(daily.items())),
    }


def _deltas(current: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    if previous is None:
        return {}
    result = {}
    for key in ("active_seconds", "idle_seconds", "window_switches"):
        before = previous[key]
        change = current[key] - before
        result[key] = {
            "absolute": change,
            "percent": round(change / before * 100, 1) if before else None,
        }
    return result


def _normalize_seven_day_baseline(
    aggregate: dict[str, Any], target_seconds: int
) -> dict[str, Any]:
    """Scale a complete seven-day aggregate to the current report window."""
    factor = target_seconds / int(timedelta(days=7).total_seconds())
    normalized = dict(aggregate)
    for key in ("active_seconds", "idle_seconds", "window_switches"):
        normalized[key] = round(aggregate[key] * factor)
    for key in ("top_apps", "top_categories", "top_sites"):
        normalized[key] = [
            {**item, "seconds": round(item["seconds"] * factor)}
            for item in aggregate[key]
        ]
    normalized["daily_active_seconds"] = {}
    normalized["normalization"] = {
        "source_days": 7,
        "target_seconds": target_seconds,
    }
    return normalized


def _major_activities(start: datetime, end: datetime, now: datetime, limit: int) -> list[dict[str, Any]]:
    durations: Counter[tuple[str, str]] = Counter()
    for item in browser_timeline(start, end, now=now):
        if item.is_idle:
            continue
        title = sanitize_title(item.window_title)
        if not title:
            continue
        durations[(item.process_name, title)] += item.duration_seconds
    return [
        {"application": app, "title": title, "seconds": seconds}
        for (app, title), seconds in durations.most_common()
        if seconds >= 60
    ][:limit]


def _oldest_activity(now: datetime) -> datetime:
    with get_db().connect() as conn:
        row = conn.execute("SELECT MIN(start_time) FROM window_activity").fetchone()
    if not row or not row[0]:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    return datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")


def _compact_all_history(aggregate: dict[str, Any], now: datetime) -> None:
    daily = aggregate.pop("daily_active_seconds", {})
    current_month = now.year * 12 + now.month
    monthly: Counter[str] = Counter()
    yearly: Counter[str] = Counter()
    for day, seconds in daily.items():
        value = datetime.strptime(day, "%Y-%m-%d")
        month_index = value.year * 12 + value.month
        if month_index >= current_month - 59:
            monthly[value.strftime("%Y-%m")] += seconds
        else:
            yearly[str(value.year)] += seconds
    aggregate["monthly_active_seconds"] = dict(sorted(monthly.items()))
    aggregate["yearly_active_seconds"] = dict(sorted(yearly.items()))


def build_report_payload(
    report_range: str,
    *,
    now: datetime | None = None,
    config: AppConfig | None = None,
) -> dict[str, Any]:
    del config  # Reserved for future local privacy settings.
    effective_now = (now or datetime.now()).replace(microsecond=0)
    bounds = report_bounds(report_range, effective_now)
    start = _oldest_activity(effective_now) if report_range == "all" else bounds.current_start
    current = _aggregate(start, bounds.current_end, effective_now)
    if report_range == "all":
        _compact_all_history(current, effective_now)
    previous = None
    if bounds.comparison_start and bounds.comparison_end:
        previous = _aggregate(bounds.comparison_start, bounds.comparison_end, effective_now)
        if report_range == "yesterday_today":
            target_seconds = int((bounds.current_end - bounds.current_start).total_seconds())
            previous = _normalize_seven_day_baseline(previous, target_seconds)
    major = _major_activities(start, bounds.current_end, effective_now, 40)
    windows = {"current": (start, bounds.current_end)}
    if bounds.comparison_start and bounds.comparison_end:
        windows["comparison"] = (bounds.comparison_start, bounds.comparison_end)
    coverage = get_collection_quality(effective_now, windows=windows)["coverage"]
    payload: dict[str, Any] = {
        "range": report_range,
        "range_start": start.strftime("%Y-%m-%d %H:%M:%S"),
        "range_end": bounds.current_end.strftime("%Y-%m-%d %H:%M:%S"),
        "current": current,
        "comparison": previous,
        "changes": _deltas(current, previous),
        "major_activities": major,
        "coverage": {key: {"status": entry["status"], "covered_seconds": entry["covered_seconds"]}
                     for key, entry in coverage.items()},
    }
    fingerprint = {key: value for key, value in payload.items() if key != "range_end"}
    if previous and "normalization" in previous:
        fingerprint["comparison"] = {key: value for key, value in previous.items()
                                     if key != "normalization"}
    encoded = json.dumps(fingerprint, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    payload["payload_hash"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return payload
