"""Kişinin kendi hesabı, unutulan parola ve herkese açık KVKK / gizlilik sayfaları."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, models
from ..auth import (
    get_current_user,
    optional_user,
    password_error,
    set_password,
    set_session_cookie,
    users_by_identifier,
    verify_password,
)
from ..database import get_db
from ..services import login_guard, push
from ..services import notify as notify_service
from ..services.people import can_manage_user, site_ids_of
from ..templating import templates

router = APIRouter()

FORGOT_REPEAT = timedelta(hours=1)  # aynı kişi için yöneticiye saatte en çok bir bildirim


@router.get("/hesabim")
def my_account(request: Request, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    device = push.current_device(db, request)
    return templates.TemplateResponse(request, "hesabim.html", {
        "user": user,
        "push_key": push.public_key(config.PUSH_KEY) if config.PUSH_KEY else None,
        "push_kinds": push.KINDS,
        "push_on": device.kinds.split(",") if device and device.user_id == user.id else [],
    })


class PushSubscription(BaseModel):
    endpoint: str
    p256dh: str
    auth: str
    kinds: list[str]


@router.post("/push")
def push_on(
    body: PushSubscription, request: Request,
    user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
):
    kinds = [k for k in push.KINDS if k in body.kinds]
    if not config.PUSH_KEY or not kinds or not push.valid_subscription(body.endpoint, body.p256dh, body.auth):
        raise HTTPException(400, "Bildirim kaydı geçersiz")
    response = Response(status_code=204)
    response.set_cookie(
        push.COOKIE, push.save_device(db, user, body.endpoint, body.p256dh, body.auth, kinds),
        max_age=push.COOKIE_MAX_AGE, httponly=True, samesite="lax", secure=request.url.scheme == "https",
    )
    return response


@router.post("/push/off")
def push_off(request: Request, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    push.forget_device(db, request)
    response = Response(status_code=204)
    response.delete_cookie(push.COOKIE)
    return response


@router.post("/hesabim/parola")
def change_password(
    request: Request,
    current: str = Form(""),
    password: str = Form(""),
    password2: str = Form(""),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account, ip = f"parola:{user.id}", login_guard.client_ip(request)
    if login_guard.is_blocked(db, account, ip):
        error = login_guard.BLOCKED_MESSAGE
    elif not verify_password(current, user.password_hash):
        login_guard.record(db, account, ip)
        error = "Şu anki parolanız hatalı"
    elif password != password2:
        error = "Yeni parolalar birbirini tutmuyor"
    elif password == current:
        error = "Yeni parola eskisinden farklı olmalı"
    else:
        error = password_error(password)
    if error:
        return RedirectResponse(f"/hesabim?err={error}", status_code=303)
    set_password(user, password)
    login_guard.clear(db, account, ip)  # commit eder
    response = RedirectResponse(
        "/hesabim?msg=Parolanız değişti. Diğer cihazlardaki oturumlarınız kapatıldı.", status_code=303
    )
    set_session_cookie(response, user, request)
    return response


@router.get("/parolami-unuttum")
def forgot_form(request: Request):
    return templates.TemplateResponse(request, "parolami_unuttum.html", {"sent": False, "error": None})


def _reset_helpers(db: Session, person: models.User) -> set[int]:
    """Kişiye bağlantı üretebilecek yöneticiler: sitesine atanmış olanlar, yoksa süper yöneticiler."""
    able = [
        m for m in db.scalars(select(models.User).where(
            models.User.role == models.ROLE_SITE_MANAGER, models.User.is_active.is_(True), models.User.id != person.id
        ))
        if can_manage_user(m, person)
    ]
    sites = site_ids_of(person)
    assigned = {m.id for m in able if sites & {s.id for s in m.managed_sites}}
    return assigned or {m.id for m in able}


@router.post("/parolami-unuttum")
def forgot_password(request: Request, email: str = Form(""), db: Session = Depends(get_db)):
    """Site yöneticisine haber verir; yönetici parola yenileme bağlantısı gönderir.

    Yanıt, hesap olsa da olmasa da aynıdır: kimin kayıtlı olduğu buradan öğrenilemez.
    """
    account, ip = "unuttum:" + login_guard.account_key(email), login_guard.client_ip(request)
    if login_guard.is_blocked(db, account, ip):
        return templates.TemplateResponse(
            request, "parolami_unuttum.html", {"sent": False, "error": login_guard.BLOCKED_MESSAGE}, status_code=429
        )
    repeated = login_guard.seen_within(db, account, FORGOT_REPEAT)
    login_guard.record(db, account, ip)
    if not repeated:
        for person in users_by_identifier(db, email):
            notify_service.notify(
                db, _reset_helpers(db, person), f"Parola yenileme isteği: {person.full_name}",
                "Bağlantıyı yalnız kişinin sizde kayıtlı telefonuna gönderin.",
                link=f"/invites?kisi={person.id}",
            )
    return templates.TemplateResponse(request, "parolami_unuttum.html", {"sent": True, "error": None})


def _legal_page(request: Request, template: str, user: models.User | None):
    controller = config.DATA_CONTROLLER
    return templates.TemplateResponse(
        request, template, {"user": user, "sorumlu": controller, "taslak": not all(controller.values())}
    )


@router.get("/kvkk")
def kvkk(request: Request, user: models.User | None = Depends(optional_user)):
    return _legal_page(request, "yasal/kvkk.html", user)


@router.get("/gizlilik")
def privacy(request: Request, user: models.User | None = Depends(optional_user)):
    return _legal_page(request, "yasal/gizlilik.html", user)
