import os
import json
import sqlite3
from typing import Optional, Any
import anyio
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Query, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from src.auth import (
    ensure_csrf_token,
    MAX_LOGIN_BODY_BYTES,
    authenticate_admin,
    generate_csrf_token,
    get_secret_key,
    is_production,
    login_rate_limiter,
    read_bounded_body,
    require_admin,
    verify_csrf_token,
)

from src.store import init_db
from src.models import (
    REVIEW_DECISIONS_ALLOWED,
    EDUCATION_LEVELS_ALLOWED,
    PARTICIPATION_MODE_ALLOWED,
    CITIZENSHIP_REQ_ALLOWED,
    PARTICIPATION_COST_ALLOWED,
    COMPENSATION_ALLOWED,
)

load_dotenv()

router = APIRouter()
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


@router.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    q: Optional[str] = Query(None, description="Search keyword"),
    status: Optional[str] = Query(None, description="Eligibility filter"),
    education: Optional[str] = Query(None, description="Education level filter"),
    mode: Optional[str] = Query(None, description="Participation mode filter"),
    citizenship: Optional[str] = Query(None, description="Citizenship requirement filter"),
    country: Optional[str] = Query(None, description="Country filter"),
    cost: Optional[str] = Query(None, description="Cost filter"),
    compensation: Optional[str] = Query(None, description="Compensation filter"),
    age: Optional[str] = Query(None, description="Applicant age filter"),
):
    db_path = get_db_path()
    conn = init_db(db_path)
    conn.row_factory = sqlite3.Row

    query = "SELECT * FROM opportunities WHERE review_status = 'approved'"
    params = []

    if status and status.strip() and status.strip() != "all":
        st_val = status.strip()
        if st_val in ("verified_eligible", "likely_eligible", "unconfirmed"):
            query += " AND eligibility_status = ?"
            params.append(st_val)
        else:
            query += " AND 1 = 0"

    if q and q.strip():
        query += " AND (title LIKE ? OR raw_content LIKE ?)"
        params.extend([f"%{q.strip()}%", f"%{q.strip()}%"])

    if education and education.strip() and education.strip() != "all":
        ed_val = education.strip()
        if ed_val in EDUCATION_LEVELS_ALLOWED:
            query += """ AND (
                education_levels IS NOT NULL
                AND json_valid(education_levels)
                AND EXISTS (
                    SELECT 1 FROM json_each(education_levels)
                    WHERE value = ? OR value = 'open_to_all'
                )
            )"""
            params.append(ed_val)
        else:
            query += " AND 1 = 0"

    if mode and mode.strip() and mode.strip() != "all":
        m_val = mode.strip()
        if m_val in ("individual", "team"):
            query += " AND (participation_mode = ? OR participation_mode = 'both')"
            params.append(m_val)
        elif m_val == "both":
            query += " AND participation_mode = 'both'"
        else:
            query += " AND 1 = 0"

    if citizenship and citizenship.strip() and citizenship.strip() != "all":
        cit_val = citizenship.strip()
        if cit_val in CITIZENSHIP_REQ_ALLOWED and cit_val != "unknown":
            query += " AND citizenship_requirement = ?"
            params.append(cit_val)
        else:
            query += " AND 1 = 0"

    if country and country.strip() and country.strip() != "all":
        c_code = country.strip().upper()
        query += """ AND (
            (
                eligible_countries IS NOT NULL
                AND json_valid(eligible_countries)
                AND EXISTS (
                    SELECT 1 FROM json_each(eligible_countries) WHERE UPPER(value) = ?
                )
            )
            OR (
                citizenship_requirement = 'global'
                AND (
                    eligible_countries IS NULL
                    OR (json_valid(eligible_countries) AND json_array_length(eligible_countries) = 0)
                )
            )
        )"""
        params.append(c_code)

    if cost and cost.strip() and cost.strip() != "all":
        cost_val = cost.strip()
        if cost_val in PARTICIPATION_COST_ALLOWED and cost_val != "unknown":
            query += " AND participation_cost = ?"
            params.append(cost_val)
        else:
            query += " AND 1 = 0"

    if compensation and compensation.strip() and compensation.strip() != "all":
        comp_val = compensation.strip()
        if comp_val in COMPENSATION_ALLOWED and comp_val != "unknown":
            query += " AND compensation = ?"
            params.append(comp_val)
        else:
            query += " AND 1 = 0"

    # Browsers send age= when the box is blank; treat that as no age given.
    if age is not None:
        age = age.strip()
        if age == "":
            age = None
        else:
            try:
                age = int(age)
            except ValueError:
                age = -1  # invalid input matches nothing

    if age is not None:
        if age < 0:
            query += " AND 1 = 0"
        else:
            # Compatibility bound check: excludes opportunities whose known age bounds
            # disqualify the applicant age; unspecified bounds remain "Not specified".
            query += " AND (min_age IS NULL OR min_age <= ?) AND (max_age IS NULL OR max_age >= ?)"
            params.extend([age, age])

    inc = request.query_params.get("include_closed", "").strip().lower()
    if inc not in ("1", "true", "yes"):
        query += " AND (deadline IS NULL OR deadline >= date('now')) AND (lifecycle_status IS NULL OR lifecycle_status != 'closed')"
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
            "selected_education": education or "all",
            "selected_mode": mode or "all",
            "selected_citizenship": citizenship or "all",
            "selected_country": country or "",
            "selected_cost": cost or "all",
            "selected_compensation": compensation or "all",
            "selected_age": age if age is not None else "",
        },
    )


from urllib.parse import parse_qs
from fastapi.responses import RedirectResponse
from src.store import apply_review_decision


@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    if request.session.get("authenticated") is True:
        return RedirectResponse(url="/review", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={},
    )


@router.post("/login", response_class=HTMLResponse)
async def login_action(request: Request):
    client_ip = request.client.host if request.client else "unknown"
    if not login_rate_limiter.is_allowed(client_ip):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Too many login attempts. Please try again later."},
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    try:
        raw_bytes = await read_bounded_body(request, max_bytes=MAX_LOGIN_BODY_BYTES)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_413_CONTENT_TOO_LARGE:
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={"error": "Login request payload exceeds the 8 KB limit."},
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )
        raise

    raw = raw_bytes.decode("utf-8", errors="ignore")
    parsed = parse_qs(raw, keep_blank_values=True)
    username = (parsed.get("username", [""])[0] or "").strip()
    password = parsed.get("password", [""])[0] or ""

    try:
        authenticated = await anyio.to_thread.run_sync(
            authenticate_admin, username, password
        )
    except RuntimeError:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Server authentication configuration error."},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if authenticated:
        request.session.clear()
        request.session["authenticated"] = True
        request.session["admin_user"] = username
        request.session["csrf_token"] = generate_csrf_token()
        return RedirectResponse(url="/review", status_code=status.HTTP_303_SEE_OTHER)

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": "Invalid username or password."},
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


@router.post("/logout")
async def logout_action(
    request: Request,
    _admin: str = Depends(require_admin),
):
    raw_bytes = await read_bounded_body(request, max_bytes=MAX_LOGIN_BODY_BYTES)
    raw = raw_bytes.decode("utf-8", errors="ignore")
    csrf_token = (parse_qs(raw).get("csrf_token", [""])[0] or "").strip()
    verify_csrf_token(request, csrf_token)
    request.session.clear()
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/review", response_class=HTMLResponse)
async def review_queue(request: Request):
    if request.session.get("authenticated") is not True or not request.session.get("admin_user"):
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    csrf_token = ensure_csrf_token(request)
    st = request.query_params.get("status", "all").strip().lower()
    conn = init_db(get_db_path())
    conn.row_factory = sqlite3.Row
    sql = "SELECT * FROM opportunities"
    params = []
    if st in ("pending_review", "approved", "rejected"):
        sql += " WHERE review_status = ?"
        params.append(st)
    sql += " ORDER BY discovered_at DESC"
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="review.html",
        context={
            "opportunities": rows,
            "selected_status": st,
            "csrf_token": csrf_token,
            "admin_user": request.session.get("admin_user"),
        },
    )


@router.post("/review/{record_id}")
async def review_action(
    record_id: str,
    request: Request,
    admin_user: str = Depends(require_admin),
):
    raw_bytes = await read_bounded_body(request, max_bytes=MAX_LOGIN_BODY_BYTES)
    raw = raw_bytes.decode("utf-8", errors="ignore")
    parsed = parse_qs(raw, keep_blank_values=True)
    csrf_token = (parsed.get("csrf_token", [""])[0] or "").strip()
    verify_csrf_token(request, csrf_token)

    dec = (parsed.get("decision", [""])[0] or "").strip()
    if dec not in REVIEW_DECISIONS_ALLOWED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid review decision",
        )

    conn = init_db(get_db_path())
    try:
        apply_review_decision(conn, record_id, dec, admin_user)
    finally:
        conn.close()
    return RedirectResponse(url="/review", status_code=status.HTTP_303_SEE_OTHER)


def create_app() -> FastAPI:
    prod = is_production()
    application = FastAPI(
        title="Opportunity Radar",
        docs_url=None if prod else "/docs",
        redoc_url=None if prod else "/redoc",
        openapi_url=None if prod else "/openapi.json",
    )
    application.add_middleware(
        SessionMiddleware,
        secret_key=get_secret_key(),
        session_cookie="radar_session",
        https_only=prod,
        same_site="lax",
        max_age=3600 * 8,
    )
    application.include_router(router)
    return application


app = create_app()
