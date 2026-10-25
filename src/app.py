from pathlib import Path
from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from typing import Optional
from src.store import init_db

BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="Opportunity Radar")

@app.get("/", response_class=HTMLResponse)
def read_root(
    request: Request,
    q: Optional[str] = Query(None, description="Search keyword"),
    status: Optional[str] = Query(None, description="Eligibility filter")
):
    conn = init_db("opportunities.db")
    conn.row_factory = lambda c, r: dict(zip([col[0] for col in c.description], r))
    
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
    opportunities = cursor.fetchall()
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "opportunities": opportunities,
            "q": q or "",
            "selected_status": status or "all"
        }
    )
