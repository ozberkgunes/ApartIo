from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import end_sessions, hash_password, password_error, require_role, set_password, set_session_cookie
from ..database import get_db
from ..models import ROLE_BUILDING_MANAGER, ROLE_SITE_MANAGER
from ..services.people import normalize_phone
from ..templating import templates

router = APIRouter()


def _contact_error(email: str, phone: str, password: str) -> str | None:
    if email and "@" not in email:
        return "Geçerli bir e-posta girin"
    if phone and normalize_phone(phone) is None:
        return "Telefon numarası anlaşılamadı"
    if password and (error := password_error(password)):
        return error
    if password and not (email or phone):
        return "Giriş için e-posta veya telefon gerekli"
    return None


@router.get("/users")
def list_users(
    request: Request,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)),
    db: Session = Depends(get_db),
):
    users = scoping.scoped_users(db, user)
    return templates.TemplateResponse(request, "users/list.html", {"user": user, "users": users})


@router.get("/users/new")
def new_user_form(
    request: Request,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    blocks = db.scalars(select(models.Block)).all()
    return templates.TemplateResponse(
        request, "users/form.html", {"user": user, "edit_user": None, "blocks": blocks}
    )


@router.post("/users/new")
def create_user(
    email: str = Form(""),
    full_name: str = Form(...),
    phone: str = Form(""),
    role: str = Form(...),
    block_id: str = Form(""),
    password: str = Form(""),
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    email, phone = email.strip().lower(), phone.strip()
    if error := _contact_error(email, phone, password):
        return RedirectResponse(f"/users/new?err={error}", status_code=303)
    if email and db.scalar(select(models.User).where(models.User.email == email)):
        return RedirectResponse("/users/new?err=Bu e-posta zaten kayıtlı", status_code=303)
    if role not in models.ROLE_LABELS:
        raise HTTPException(400, "Geçersiz rol")
    new_user = models.User(
        email=email or None,
        full_name=full_name.strip(),
        phone=normalize_phone(phone),
        role=role,
        block_id=int(block_id) if role == ROLE_BUILDING_MANAGER and block_id else None,
        password_hash=hash_password(password) if password else None,
    )
    db.add(new_user)
    db.commit()
    return RedirectResponse("/users?msg=Kullanıcı oluşturuldu", status_code=303)


@router.get("/users/{user_id}/edit")
def edit_user_form(
    user_id: int,
    request: Request,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    edit_user = db.get(models.User, user_id)
    if edit_user is None:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    blocks = db.scalars(select(models.Block)).all()
    return templates.TemplateResponse(
        request, "users/form.html", {"user": user, "edit_user": edit_user, "blocks": blocks}
    )


@router.post("/users/{user_id}/edit")
def update_user(
    user_id: int,
    request: Request,
    email: str = Form(""),
    full_name: str = Form(...),
    phone: str = Form(""),
    role: str = Form(...),
    block_id: str = Form(""),
    password: str = Form(""),
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    edit_user = db.get(models.User, user_id)
    if edit_user is None:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    if role not in models.ROLE_LABELS:
        raise HTTPException(400, "Geçersiz rol")
    email, phone = email.strip().lower(), phone.strip()
    if error := _contact_error(email, phone, password):
        return RedirectResponse(f"/users/{user_id}/edit?err={error}", status_code=303)
    if edit_user.password_hash and not (email or phone):
        return RedirectResponse(
            f"/users/{user_id}/edit?err=Hesabı olan kişinin e-postası veya telefonu olmalı",
            status_code=303,
        )
    existing = db.scalar(select(models.User).where(models.User.email == email)) if email else None
    if existing and existing.id != user_id:
        return RedirectResponse(
            f"/users/{user_id}/edit?err=Bu e-posta zaten kayıtlı", status_code=303
        )
    edit_user.email = email or None
    edit_user.full_name = full_name.strip()
    edit_user.phone = normalize_phone(phone)
    edit_user.role = role
    edit_user.block_id = int(block_id) if role == ROLE_BUILDING_MANAGER and block_id else None
    if password:
        set_password(edit_user, password)
    db.commit()
    response = RedirectResponse("/users?msg=Kullanıcı güncellendi", status_code=303)
    if password and edit_user.id == user.id:  # kendi oturumu açık kalsın
        set_session_cookie(response, user, request)
    return response


@router.post("/users/{user_id}/toggle")
def toggle_user(
    user_id: int,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    target = db.get(models.User, user_id)
    if target is None:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    if target.id == user.id:
        return RedirectResponse("/users?err=Kendi hesabınızı pasifleştiremezsiniz", status_code=303)
    target.is_active = not target.is_active
    if not target.is_active:
        end_sessions(target)
    db.commit()
    msg = "Kullanıcı aktifleştirildi" if target.is_active else "Kullanıcı pasifleştirildi"
    return RedirectResponse(f"/users?msg={msg}", status_code=303)
