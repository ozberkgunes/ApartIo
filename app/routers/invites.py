"""Davet bağlantıları: yönetici bağlantı üretir, kişi parolasını kendisi belirler."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import (
    INVITE_VALID_DAYS,
    create_invite,
    find_invited_user,
    password_error,
    require_role,
    set_password,
    set_session_cookie,
)
from ..database import get_db
from ..models import ROLE_BUILDING_MANAGER, ROLE_RESIDENT, ROLE_SITE_MANAGER
from ..services.people import can_manage_user, whatsapp_number
from ..templating import templates

router = APIRouter()
managers_only = require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)

# Bağlantı bir anahtardır: önbelleğe yazılmasın, başka siteye referans olarak gitmesin.
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def _invitable(db: Session, manager: models.User) -> list[models.User]:
    """Bağlantı üretilebilecek kişiler. Açılmış hesabın parolasını yalnız site yöneticisi sıfırlatabilir."""
    people = [u for u in scoping.scoped_users(db, manager) if u.is_active and can_manage_user(manager, u)]
    if manager.role == ROLE_SITE_MANAGER:
        return people
    return [u for u in people if u.role == ROLE_RESIDENT and not u.password_hash]


@router.get("/invites")
def list_invites(
    request: Request,
    kisi: int | None = None,  # "Parolamı unuttum" bildiriminden gelen kişi
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    invitable = _invitable(db, user)
    return templates.TemplateResponse(
        request,
        "invites/list.html",
        {
            "user": user,
            "people": [u for u in invitable if not u.password_hash],
            "asked": next((u for u in invitable if u.id == kisi), None),
        },
    )


@router.post("/invites")
def create_invites(
    request: Request,
    user_ids: list[int] = Form([]),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    if not user_ids:
        return RedirectResponse("/invites?err=Önce davet edilecek kişileri seçin", status_code=303)
    allowed = {u.id: u for u in _invitable(db, user)}
    if any(i not in allowed for i in user_ids):
        raise HTTPException(403, "Bu kişi için bağlantı oluşturma yetkiniz yok.")
    base = str(request.base_url)
    links = []
    for person in (allowed[i] for i in dict.fromkeys(user_ids)):
        reset = bool(person.password_hash)
        url = f"{base}davet/{create_invite(person)}"
        purpose = "parolanızı yenilemek" if reset else "site yönetim sistemindeki hesabınızı açmak"
        message = (
            f"Merhaba {person.full_name}, {purpose} için bağlantınız: {url}\n"
            f"Bağlantı size özeldir, {INVITE_VALID_DAYS} gün geçerlidir."
        )
        number = whatsapp_number(person.phone)
        links.append({
            "person": person, "url": url, "message": message, "reset": reset,
            "whatsapp": f"https://wa.me/{number}?text={quote(message)}" if number else None,
        })
    db.commit()
    return templates.TemplateResponse(
        request,
        "invites/links.html",
        {
            "user": user, "links": links, "valid_days": INVITE_VALID_DAYS,
            "local_only": request.url.hostname in ("127.0.0.1", "localhost"),
        },
        headers=PRIVATE_HEADERS,
    )


def _invite_page(request: Request, person: models.User | None, error: str | None = None, email: str = "",
                 status_code: int = 200):
    return templates.TemplateResponse(
        request, "davet.html", {"person": person, "error": error, "email": email},
        status_code=status_code, headers=PRIVATE_HEADERS,
    )


@router.get("/davet/{token}")
def open_invite(token: str, request: Request, db: Session = Depends(get_db)):
    person = find_invited_user(db, token)
    return _invite_page(request, person, email=(person.email or "") if person else "",
                        status_code=200 if person else 410)


@router.post("/davet/{token}")
def use_invite(
    token: str,
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    password2: str = Form(""),
    db: Session = Depends(get_db),
):
    person = find_invited_user(db, token)
    if person is None:
        return _invite_page(request, None, status_code=410)
    email = email.strip().lower()

    error = password_error(password)
    if not error and password != password2:
        error = "Parolalar birbirini tutmuyor."
    if not error and email and ("@" not in email or len(email) > 255):
        error = "Geçerli bir e-posta girin."
    if not error and email and db.scalar(
        select(models.User.id).where(models.User.email == email, models.User.id != person.id)
    ):
        error = "Bu e-posta başka bir hesapta kayıtlı."
    if not error and not email:
        # Telefon tek giriş bilgisi olacaksa başka bir hesapla paylaşılmamalı
        shared = person.phone and db.scalar(
            select(models.User.id).where(
                models.User.phone == person.phone, models.User.id != person.id,
                models.User.password_hash.is_not(None),
            ).limit(1)
        )
        if not person.phone or shared:
            error = "Giriş yapabilmek için e-posta adresinizi yazın."
    if error:
        return _invite_page(request, person, error, email, status_code=400)

    person.email = email or None
    set_password(person, password)
    db.commit()
    response = RedirectResponse("/", status_code=303, headers=PRIVATE_HEADERS)
    set_session_cookie(response, person, request)
    return response
