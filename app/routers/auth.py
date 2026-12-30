from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .. import models
from ..auth import optional_user, set_session_cookie, users_by_identifier, verify_password
from ..config import SESSION_COOKIE
from ..database import get_db
from ..services import login_guard, push
from ..templating import templates

router = APIRouter()


def _find_login_user(db: Session, identifier: str, password: str) -> models.User | None:
    """E-posta ya da telefonla giriş. Aynı telefonu paylaşan hesaplardan yalnız parolası tutan alınır."""
    matches = [u for u in users_by_identifier(db, identifier) if verify_password(password, u.password_hash)]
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
    def rejected(error: str, status_code: int):
        return templates.TemplateResponse(
            request, "login.html", {"user": None, "error": error}, status_code=status_code
        )

    account, ip = login_guard.account_key(email), login_guard.client_ip(request)
    if login_guard.is_blocked(db, account, ip):
        return rejected(login_guard.BLOCKED_MESSAGE, 429)
    user = _find_login_user(db, email, password)
    if user is None:
        login_guard.record(db, account, ip)
        return rejected("Giriş bilgileri hatalı.", 401)
    login_guard.clear(db, account, ip)
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, user, request)
    return response


@router.get("/logout")
def logout(request: Request, user: models.User | None = Depends(optional_user), db: Session = Depends(get_db)):
    if user:
        push.forget_device(db, request)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    response.delete_cookie(push.COOKIE)
    return response
