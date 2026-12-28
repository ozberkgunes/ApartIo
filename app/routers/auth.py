from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..auth import set_session_cookie, verify_password
from ..config import SESSION_COOKIE
from ..database import get_db
from ..services.people import normalize_phone
from ..templating import templates

router = APIRouter()


def _find_login_user(db: Session, identifier: str, password: str) -> models.User | None:
    """E-posta ya da telefonla giriş. Aynı telefonu paylaşan hesaplardan yalnız parolası tutan alınır."""
    identifier = identifier.strip()
    q = select(models.User).where(models.User.is_active.is_(True))
    if "@" in identifier:
        q = q.where(models.User.email == identifier.lower())
    else:
        phone = normalize_phone(identifier)
        if phone is None:
            return None
        q = q.where(models.User.phone == phone)
    matches = [u for u in db.scalars(q) if verify_password(password, u.password_hash)]
    return matches[0] if len(matches) == 1 else None


@router.get("/login")
def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"user": None, "error": None})


@router.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = _find_login_user(db, email, password)
    if user is None:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"user": None, "error": "Giriş bilgileri hatalı."},
            status_code=401,
        )
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, user)
    return response


@router.get("/logout")
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response
