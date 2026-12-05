"""Dashboard — mount static HTML dashboard."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse



_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_DASHBOARD_PATH = _STATIC_DIR / "dashboard.html"
dashboard_router = APIRouter()


def get_dashboard_html() -> str:
    """Read the dashboard HTML file. Returns the raw content."""
    if _DASHBOARD_PATH.exists():
        return _DASHBOARD_PATH.read_text(encoding="utf-8")
    return "<h1>Dashboard</h1><p>static/dashboard.html not found.</p>"


@dashboard_router.get("/", response_class=HTMLResponse)
def dashboard():
    return get_dashboard_html()


@dashboard_router.get("/assets/chart.umd.js", response_class=FileResponse, include_in_schema=False)
def chart_asset():
    return FileResponse(_STATIC_DIR / "vendor" / "chart.umd.js", media_type="text/javascript")
