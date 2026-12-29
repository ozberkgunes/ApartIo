"""Kullanıcı kayıtları. Kimin kimi yönetebileceği: services/people.can_manage_user.

Rol, site ve süper yetki atamasını yalnız süper yönetici (süper yetkiyi yalnız hesap sahibi) yapar.
Başkasının parolasını yalnız süper yönetici yazabilir; diğerleri parola bağlantısı gönderir.
"""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import end_sessions, password_error, require_role, set_password, set_session_cookie
from ..database import get_db
from ..models import ROLE_BUILDING_MANAGER, ROLE_SITE_MANAGER
from ..services.people import can_manage_user, normalize_phone
from ..templating import templates, window_response

router = APIRouter()
site_manager_only = require_role(ROLE_SITE_MANAGER)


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


def _managed_user(db: Session, user: models.User, user_id: int) -> models.User:
    person = db.get(models.User, user_id)
    if person is None:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    if not can_manage_user(user, person):
        raise HTTPException(403, "Bu kullanıcıyı yönetme yetkiniz yok.")
    return person


def _check_password_right(user: models.User, password: str) -> None:
    if password and not user.is_superadmin:
        raise HTTPException(403, "Parolayı yalnız süper yönetici belirleyebilir. Parola bağlantısı gönderin.")


def _set_role(
    db: Session, user: models.User, person: models.User, role: str, block_id: str,
    site_id: str, site_ids: list[int], superadmin: bool,
) -> None:
    """Rolü ve bağlı olduğu blok/siteleri yazar; yetkiyi aşan istek 403 olur."""
    if role not in models.ROLE_LABELS:
        raise HTTPException(400, "Geçersiz rol")
    sites = {s.id: s for s in scoping.scoped_sites(db, user)}
    if person is user:
        # Kimse kendi rolünü değiştiremez; süper yönetici yalnız hangi sitelere atandığını seçer
        if user.is_superadmin:
            person.managed_sites = [sites[i] for i in site_ids if i in sites]
        return
    if role == ROLE_SITE_MANAGER and not user.is_superadmin:
        raise HTTPException(403, "Site yöneticisini yalnız süper yönetici atayabilir.")
    if role != ROLE_SITE_MANAGER:
        superadmin = False
    if superadmin != bool(person.is_superadmin) and not user.is_owner:
        raise HTTPException(403, "Süper yetkiyi yalnız hesap sahibi verip geri alabilir.")

    block = None
    if role == ROLE_BUILDING_MANAGER and block_id:
        block = db.get(models.Block, int(block_id)) if block_id.isdigit() else None
        if block is None:
            raise HTTPException(404, "Blok bulunamadı")
        scoping.check_site(db, user, block.site_id)
    person.role, person.block, person.is_superadmin = role, block, superadmin
    person.managed_sites = [sites[i] for i in site_ids if i in sites] if role == ROLE_SITE_MANAGER else []
    if role != ROLE_SITE_MANAGER:
        chosen = block.site_id if block else int(site_id) if site_id.isdigit() else None
        if chosen is None and person.site_id is None and len(sites) == 1:
            chosen = next(iter(sites))
        if chosen is not None:
            scoping.check_site(db, user, chosen)
            person.site_id = chosen


def _form_window(request: Request, db: Session, user: models.User, edit_user: models.User | None):
    sites = scoping.scoped_sites(db, user)
    roles = {r: label for r, label in models.ROLE_LABELS.items() if r != ROLE_SITE_MANAGER or user.is_superadmin}
    context = {
        "user": user, "edit_user": edit_user, "blocks": scoping.scoped_blocks(db, user), "sites": sites,
        "roles": roles, "is_self": edit_user is not None and edit_user.id == user.id,
        "assigned": {s.id for s in edit_user.managed_sites} if edit_user else set(),
    }
    anchor = f"kullanici-{edit_user.id}" if edit_user else "yeni"
    return window_response(request, "users/_form.html", context, "/users", anchor)


@router.get("/users")
def list_users(
    request: Request,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)),
    db: Session = Depends(get_db),
):
    users = scoping.scoped_users(db, user)
    manageable = {u.id for u in users if can_manage_user(user, u)}
    # Yönetici hesapları (iletişim bilgileriyle) yalnız onları yönetebilene listelenir
    users = [u for u in users if u.role != ROLE_SITE_MANAGER or u.id in manageable]
    return templates.TemplateResponse(
        request, "users/list.html", {"user": user, "users": users, "manageable": manageable}
    )


@router.get("/users/new")
def new_user_form(
    request: Request,
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    return _form_window(request, db, user, None)


@router.post("/users/new")
def create_user(
    email: str = Form(""),
    full_name: str = Form(...),
    phone: str = Form(""),
    role: str = Form(...),
    block_id: str = Form(""),
    site_id: str = Form(""),
    site_ids: list[int] = Form([]),
    superadmin: str = Form(""),
    password: str = Form(""),
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    email, phone = email.strip().lower(), phone.strip()
    _check_password_right(user, password)
    if error := _contact_error(email, phone, password):
        return RedirectResponse(f"/users/new?err={error}", status_code=303)
    if email and db.scalar(select(models.User).where(models.User.email == email)):
        return RedirectResponse("/users/new?err=Bu e-posta zaten kayıtlı", status_code=303)
    new_user = models.User(
        email=email or None, full_name=full_name.strip(), phone=normalize_phone(phone), is_superadmin=False
    )
    _set_role(db, user, new_user, role, block_id, site_id, site_ids, bool(superadmin))
    if new_user.site_id is None and not user.is_superadmin:
        # Sitesiz kayıt, açan yöneticiye de görünmezdi
        return RedirectResponse("/users/new?err=Kişinin sitesini seçin", status_code=303)
    if password:
        set_password(new_user, password)
    db.add(new_user)
    db.commit()
    return RedirectResponse("/users?msg=Kullanıcı oluşturuldu", status_code=303)


@router.get("/users/{user_id}/edit")
def edit_user_form(
    user_id: int,
    request: Request,
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    return _form_window(request, db, user, _managed_user(db, user, user_id))


@router.post("/users/{user_id}/edit")
def update_user(
    user_id: int,
    request: Request,
    email: str = Form(""),
    full_name: str = Form(...),
    phone: str = Form(""),
    role: str = Form(...),
    block_id: str = Form(""),
    site_id: str = Form(""),
    site_ids: list[int] = Form([]),
    superadmin: str = Form(""),
    password: str = Form(""),
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    edit_user = _managed_user(db, user, user_id)
    _check_password_right(user, password)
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
    _set_role(db, user, edit_user, role, block_id, site_id, site_ids, bool(superadmin))
    edit_user.email = email or None
    edit_user.full_name = full_name.strip()
    edit_user.phone = normalize_phone(phone)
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
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    target = _managed_user(db, user, user_id)
    if target.id == user.id:
        return RedirectResponse("/users?err=Kendi hesabınızı pasifleştiremezsiniz", status_code=303)
    target.is_active = not target.is_active
    if not target.is_active:
        end_sessions(target)
    db.commit()
    msg = "Kullanıcı aktifleştirildi" if target.is_active else "Kullanıcı pasifleştirildi"
    return RedirectResponse(f"/users?msg={msg}", status_code=303)
