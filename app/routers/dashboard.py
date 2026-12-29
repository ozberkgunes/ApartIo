from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import get_current_user
from ..database import get_db
from ..services import finance
from ..templating import templates

router = APIRouter()


@router.get("/")
def dashboard(
    request: Request,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    announcements = scoping.scoped_announcements(db, user)[:5]
    if user.role in models.MANAGER_ROLES:
        ctx = finance.manager_dashboard(db, user)
    else:
        ctx = finance.resident_dashboard(db, user)
    # Hiç site yokken panel, kurulum sihirbazına yönlendirir
    needs_setup = user.role == models.ROLE_SITE_MANAGER and db.scalar(select(models.Site.id).limit(1)) is None
    ctx.update({"user": user, "announcements": announcements, "needs_setup": needs_setup})
    return templates.TemplateResponse(request, "dashboard.html", ctx)


@router.post("/tour/seen")
def mark_tour_seen(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Tanıtım turu bitirildi ya da atlandı: bir daha gösterilmez."""
    if user.tour_seen_at is None:
        user.tour_seen_at = datetime.now()
        db.commit()
    return Response(status_code=204)
