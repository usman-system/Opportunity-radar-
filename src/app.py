import os
import json
import sqlite3
from typing import Optional, Any
from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.store import init_db
from src.models import (
    EDUCATION_LEVELS_ALLOWED,
    PARTICIPATION_MODE_ALLOWED,
    CITIZENSHIP_REQ_ALLOWED,
    PARTICIPATION_COST_ALLOWED,
    COMPENSATION_ALLOWED,
)

app = FastAPI(title="Opportunity Radar")
templates = Jinja2Templates(directory="templates")


def get_db_path() -> str:
    return os.environ.get("OPPORTUNITY_RADAR_DB", "opportunities.db")


def format_public_field(key: str, value: Any) -> str:
    """Format structured eligibility values safely for public cards."""
    if value is None or value == "":
        return "Not specified"

    if key in ("education_levels", "eligible_countries"):
        items = value
        if isinstance(value, str):
            val_stripped = value.strip()
            if not val_stripped:
                return "Not specified"
            try:
                parsed = json.loads(val_stripped)
                if isinstance(parsed, list):
                    items = parsed
                else:
                    items = [parsed]
            except Exception:
                # Malformed JSON fallback: never fabricate global eligibility
                if key == "eligible_countries":
                    return "Not specified"
                items = [val_stripped]

        if isinstance(items, (list, tuple)):
            clean_items = []
            for item in items:
                if item is None:
                    continue
                item_str = str(item).strip()
                if not item_str:
                    continue
                # Grounded enum display
                if key == "education_levels" and item_str in EDUCATION_LEVELS_ALLOWED:
                    clean_items.append(item_str.replace("_", " ").title())
                else:
                    clean_items.append(item_str)
            return ", ".join(clean_items) if clean_items else "Not specified"
        return str(value)

    if key in ("min_age", "max_age"):
        try:
            return str(int(value))
        except (ValueError, TypeError):
            return "Not specified"

    if key in (
        "participation_mode",
        "citizenship_requirement",
        "participation_cost",
        "compensation",
    ):
        val_str = str(value).strip()
        if val_str.lower() == "unknown":
            return "Unknown"

        # Check against defined model vocabularies
        valid_vocab = set()
        if key == "participation_mode":
            valid_vocab = PARTICIPATION_MODE_ALLOWED
        elif key == "citizenship_requirement":
            valid_vocab = CITIZENSHIP_REQ_ALLOWED
        elif key == "participation_cost":
            valid_vocab = PARTICIPATION_COST_ALLOWED
        elif key == "compensation":
            valid_vocab = COMPENSATION_ALLOWED

        if val_str in valid_vocab:
            return val_str.replace("_", " ").replace("-", " ").title()

        return val_str

    return str(value)


templates.env.filters["format_field"] = format_public_field


@app.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    q: Optional[str] = Query(None, description="Search keyword"),
    status: Optional[str] = Query(None, description="Eligibility filter"),
):
    db_path = get_db_path()
    conn = init_db(db_path)
    conn.row_factory = sqlite3.Row

    query = "SELECT * FROM opportunities WHERE review_status = 'approved'"
    params = []

    if status and status != "all":
        query += " AND eligibility_status = ?"
        params.append(status)

    if q:
        query += " AND (title LIKE ? OR raw_content LIKE ?)"
        params.extend([f"%{q}%", f"%{q}%"])

    query += " ORDER BY deadline ASC"

    cursor = conn.cursor()
    cursor.execute(query, params)
    opportunities = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "opportunities": opportunities,
            "q": q or "",
            "selected_status": status or "all",
        },
    )
