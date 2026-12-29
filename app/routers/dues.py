from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import require_role
from ..database import get_db
from ..models import ROLE_BUILDING_MANAGER, ROLE_SITE_MANAGER
from ..place_filter import PlaceFilter, place_from_query
from ..services import finance
from ..services import notify as notify_service
from ..services import unit_types as type_service
from ..templating import templates

router = APIRouter()

managers_only = require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)


AMOUNT_LIMIT = Decimal("9999999999.99")  # Numeric(12, 2) sütununa sığan en büyük tutar


def parse_amount(raw: str) -> Decimal:
    """Borç, tahsilat, gider ve aidat tutarı: '1.500' = 1500; sıfır ve eksi kabul edilmez."""
    try:
        amount = type_service.parse_dues(raw, AMOUNT_LIMIT)
    except ValueError as exc:
        raise HTTPException(400, f"{exc}. Örnek: 1.500 ya da 1500,50")
    if not amount:
        raise HTTPException(400, "Tutar sıfırdan büyük olmalı")
    return amount


def scope_options(db: Session, user: models.User) -> list[dict]:
    options = []
    for site in scoping.scoped_sites(db, user):
        options.append({"value": f"site:{site.id}", "label": f"{site.name} (tüm site)"})
        for block in site.blocks:
            options.append({"value": f"block:{block.id}", "label": block.full_name})
    return options


def parse_scope(db: Session, user: models.User, scope: str) -> tuple[int, int | None]:
    """Site yöneticisinin formda seçtiği kapsam; yönetmediği site reddedilir."""
    kind, _, raw_id = scope.partition(":")
    if not raw_id.isdigit():
        raise HTTPException(400, "Geçersiz kapsam")
    if kind == "site":
        site = db.get(models.Site, int(raw_id))
        if site is None:
            raise HTTPException(404, "Site bulunamadı")
        scoping.check_site(db, user, site.id)
        return site.id, None
    if kind == "block":
        block = db.get(models.Block, int(raw_id))
        if block is None:
            raise HTTPException(404, "Blok bulunamadı")
        scoping.check_site(db, user, block.site_id)
        return block.site_id, block.id
    raise HTTPException(400, "Geçersiz kapsam")


@router.get("/dues")
def list_dues(
    request: Request,
    place: PlaceFilter = Depends(place_from_query),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    # Tüm siteye tanımlı aidat bloğu da ilgilendirir: blok seçilince o da listede kalır
    dues_list = [d for d in scoping.scoped_dues(db, user) if place.has_record(d, include_site_wide=True)]
    options = scope_options(db, user) if user.role == ROLE_SITE_MANAGER else []
    surcharge_proposals = []
    for site in scoping.scoped_sites(db, user):
        proposal = finance.surcharge_proposal(db, site)
        if proposal:
            surcharge_proposals.append({"site": site, **proposal})
    return templates.TemplateResponse(
        request,
        "dues/list.html",
        {
            "user": user,
            "dues_list": dues_list,
            "yer": place,
            "scope_options": options,
            "surcharge_proposals": surcharge_proposals,
            "has_type_amounts": any(
                t.dues_amount for s in scoping.scoped_sites(db, user) for t in type_service.site_types(db, s.id)
            ),
        },
    )


@router.post("/dues/surcharge/apply")
def apply_surcharge(
    site_id: int = Form(...),
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    site = db.get(models.Site, site_id)
    if site is None:
        raise HTTPException(404, "Site bulunamadı")
    scoping.check_site(db, user, site_id)
    result = finance.apply_surcharge(db, site)
    if result is None:
        return RedirectResponse(
            "/dues?msg=Ek aidat koşulları oluşmadı (uygulanmış olabilir)", status_code=303
        )
    dues, created = result
    responsible_ids = {
        uid for debt in created if (uid := notify_service.responsible_user_id(debt.apartment))
    }
    notify_service.notify(
        db,
        responsible_ids,
        f"Ek aidat: {dues.period}",
        f"Gider açığı nedeniyle {dues.period} dönemi için daire başına "
        f"{dues.amount} ₺ ek aidat tahakkuk ettirildi (KMK m.20).",
        link="/debts",
    )
    return RedirectResponse(
        f"/dues?msg={len(created)} daireye ek aidat borcu oluşturuldu", status_code=303
    )


def _generate_and_notify(db: Session, dues: models.DuesDefinition) -> int:
    created = finance.generate_debts_for_dues(db, dues)
    if created:
        responsible_ids = {
            uid for debt in created if (uid := notify_service.responsible_user_id(debt.apartment))
        }
        notify_service.notify(
            db,
            responsible_ids,
            f"Yeni aidat borcu: {dues.period}",
            f"{dues.scope_label} için aidat borcunuz oluşturuldu.",
            link="/debts",
        )
    return len(created)


def _create_dues_by_type(db, site_id, block_id, period, due_date, description, generate) -> RedirectResponse:
    created, already, unpriced = type_service.dues_by_type(
        db, site_id, block_id, period, due_date, description.strip() or None
    )
    db.commit()
    parts = [f"{len(created)} daire tipi için aidat tanımı oluşturuldu"]
    if generate and created:
        parts[0] += f", {sum(_generate_and_notify(db, d) for d in created)} daireye borç yazıldı"
    if already:
        parts.append(f"{already} tipin bu dönem aidatı zaten tanımlı, atlandı")
    if unpriced:
        parts.append(f"{unpriced} dairenin tipi ya da tutarı belli değil, onlara aidat çıkmadı")
    param = "msg" if created else "err"
    return RedirectResponse(f"/dues?{param}={'. '.join(parts)}", status_code=303)


@router.post("/dues/new")
def create_dues(
    scope: str = Form(""),
    period: str = Form(...),
    amount: str = Form(""),
    due_date: str = Form(...),
    description: str = Form(""),
    mode: str = Form("fixed"),  # fixed: herkese aynı | by_type: daire tiplerindeki tutarlar
    generate: str = Form(""),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    if user.role == ROLE_BUILDING_MANAGER:
        if user.block is None:
            raise HTTPException(403, "Size atanmış bir blok yok.")
        site_id, block_id = user.block.site_id, user.block_id
    else:
        site_id, block_id = parse_scope(db, user, scope)
    if mode == "by_type":
        return _create_dues_by_type(db, site_id, block_id, period, date.fromisoformat(due_date), description, bool(generate))
    if not amount.strip():
        raise HTTPException(400, "Tutar boş olamaz")
    dues = models.DuesDefinition(
        site_id=site_id,
        block_id=block_id,
        period=period,
        amount=parse_amount(amount),
        due_date=date.fromisoformat(due_date),
        description=description.strip() or None,
    )
    db.add(dues)
    db.commit()
    return RedirectResponse("/dues?msg=Aidat tanımı oluşturuldu", status_code=303)


@router.post("/dues/{dues_id}/generate")
def generate_debts(
    dues_id: int,
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    dues = db.get(models.DuesDefinition, dues_id)
    if dues is None:
        raise HTTPException(404, "Aidat tanımı bulunamadı")
    if user.role == ROLE_SITE_MANAGER:
        scoping.check_site(db, user, dues.site_id)
    elif dues.block_id != user.block_id:
        raise HTTPException(403, "Bu aidat tanımı için borç üretme yetkiniz yok.")
    count = _generate_and_notify(db, dues)
    if count:
        msg = f"{count} daireye borç oluşturuldu"
    else:
        msg = "Yeni borç oluşturulmadı (tüm daireler için zaten üretilmiş)"
    return RedirectResponse(f"/dues?msg={msg}", status_code=303)


@router.post("/dues/{dues_id}/undo")
def undo_generated_debts(
    dues_id: int,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    dues = db.get(models.DuesDefinition, dues_id)
    if dues is None:
        raise HTTPException(404, "Aidat tanımı bulunamadı")
    scoping.check_site(db, user, dues.site_id)
    deleted = skipped = 0
    for debt in list(dues.debts):
        if debt.payments:
            skipped += 1
        else:
            db.delete(debt)
            deleted += 1
    db.commit()
    if deleted == 0 and skipped == 0:
        return RedirectResponse("/dues?msg=Silinecek üretilmiş borç yok", status_code=303)
    msg = f"{deleted} borç silindi"
    if skipped:
        msg += f" ({skipped} borçta tahsilat olduğundan atlandı)"
    param = "err" if deleted == 0 else "msg"
    return RedirectResponse(f"/dues?{param}={msg}", status_code=303)
