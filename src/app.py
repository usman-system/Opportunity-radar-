import os
import sqlite3
from typing import Optional
from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from src.store import init_db

app = FastAPI(title="Opportunity Radar")
templates = Jinja2Templates(directory="templates")

def get_db_path() -> str:
    return os.environ.get("OPPORTUNITY_RADAR_DB", "opportunities.db")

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
