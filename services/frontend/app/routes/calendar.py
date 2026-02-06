"""
Calendar page routes.

Serves the calendar page and HTMX partial templates.
"""

from datetime import datetime, timedelta
from typing import Optional
from pathlib import Path

from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

# Configure templates
templates_path = Path(__file__).parent.parent / "templates"
templates = Jinja2Templates(directory=templates_path)

router = APIRouter(tags=["calendar"])


def get_calendar_days(year: int, month: int) -> list[dict]:
    """
    Generate calendar grid data for a month.
    
    Args:
        year: Calendar year
        month: Calendar month (1-12)
        
    Returns:
        list[dict]: List of day objects for calendar grid
    """
    import calendar as cal
    
    # Get first day of month and total days
    first_day = datetime(year, month, 1)
    _, days_in_month = cal.monthrange(year, month)
    
    # Get starting weekday (0 = Monday)
    start_weekday = first_day.weekday()
    
    # Build calendar grid
    days = []
    today = datetime.now().date()
    
    # Previous month padding
    if start_weekday > 0:
        prev_month = first_day - timedelta(days=start_weekday)
        for i in range(start_weekday):
            day_date = prev_month + timedelta(days=i)
            days.append({
                "date": day_date,
                "day": day_date.day,
                "is_current_month": False,
                "is_today": day_date == today,
                "events": []
            })
    
    # Current month days
    for day in range(1, days_in_month + 1):
        day_date = datetime(year, month, day).date()
        days.append({
            "date": day_date,
            "day": day,
            "is_current_month": True,
            "is_today": day_date == today,
            "events": []
        })
    
    # Next month padding (fill to 42 cells for 6 rows)
    remaining = 42 - len(days)
    if remaining > 0:
        next_month_start = datetime(year, month, days_in_month) + timedelta(days=1)
        for i in range(remaining):
            day_date = (next_month_start + timedelta(days=i)).date()
            days.append({
                "date": day_date,
                "day": day_date.day,
                "is_current_month": False,
                "is_today": day_date == today,
                "events": []
            })
    
    return days


@router.get("/calendar", response_class=HTMLResponse)
async def calendar_page(
    request: Request,
    year: Optional[int] = None,
    month: Optional[int] = None
) -> HTMLResponse:
    """
    Render the main calendar page.
    
    Args:
        request: FastAPI request
        year: Year to display (defaults to current)
        month: Month to display (defaults to current)
    """
    now = datetime.now()
    year = year or now.year
    month = month or now.month
    
    # Calculate previous and next month
    current_date = datetime(year, month, 1)
    prev_date = current_date - timedelta(days=1)
    next_date = current_date + timedelta(days=32)
    next_date = datetime(next_date.year, next_date.month, 1)
    
    # Get calendar days
    calendar_days = get_calendar_days(year, month)
    
    return templates.TemplateResponse(
        "pages/calendar.html",
        {
            "request": request,
            "title": "Calendar",
            "year": year,
            "month": month,
            "month_name": current_date.strftime("%B"),
            "prev_year": prev_date.year,
            "prev_month": prev_date.month,
            "next_year": next_date.year,
            "next_month": next_date.month,
            "calendar_days": calendar_days,
            "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        }
    )


@router.get("/calendar/grid", response_class=HTMLResponse)
async def calendar_grid(
    request: Request,
    year: int = Query(...),
    month: int = Query(...)
) -> HTMLResponse:
    """
    Render just the calendar grid (HTMX partial).
    
    Used for navigation without full page reload.
    """
    current_date = datetime(year, month, 1)
    prev_date = current_date - timedelta(days=1)
    next_date = current_date + timedelta(days=32)
    next_date = datetime(next_date.year, next_date.month, 1)
    
    calendar_days = get_calendar_days(year, month)
    
    return templates.TemplateResponse(
        "partials/calendar_grid.html",
        {
            "request": request,
            "year": year,
            "month": month,
            "month_name": current_date.strftime("%B"),
            "prev_year": prev_date.year,
            "prev_month": prev_date.month,
            "next_year": next_date.year,
            "next_month": next_date.month,
            "calendar_days": calendar_days,
            "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        }
    )


@router.get("/calendar/day/{date}", response_class=HTMLResponse)
async def day_view(
    request: Request,
    date: str
) -> HTMLResponse:
    """
    Render day detail view (HTMX partial).
    
    Args:
        date: Date string in YYYY-MM-DD format
    """
    day_date = datetime.strptime(date, "%Y-%m-%d")
    
    return templates.TemplateResponse(
        "partials/day_view.html",
        {
            "request": request,
            "date": day_date,
            "date_str": date,
            "events": []  # Will be populated from job service
        }
    )


@router.get("/calendar/job-queue", response_class=HTMLResponse)
async def job_queue_panel(request: Request) -> HTMLResponse:
    """
    Render job queue panel (HTMX partial).
    
    Shows unscheduled jobs that can be dragged to calendar.
    """
    return templates.TemplateResponse(
        "partials/job_queue.html",
        {
            "request": request,
            "jobs": []  # Will be populated from job service
        }
    )


@router.get("/calendar/job-modal", response_class=HTMLResponse)
async def job_modal(
    request: Request,
    job_id: Optional[int] = None,
    date: Optional[str] = None
) -> HTMLResponse:
    """
    Render job create/edit modal (HTMX partial).
    
    Args:
        job_id: Job ID for editing (None for new job)
        date: Pre-selected date for new job
    """
    job = None
    if job_id:
        # TODO: Fetch job from job-service
        pass
    
    return templates.TemplateResponse(
        "partials/job_modal.html",
        {
            "request": request,
            "job": job,
            "date": date,
            "is_edit": job_id is not None
        }
    )
