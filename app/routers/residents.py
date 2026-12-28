from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import require_role
from ..database import get_db
from ..models import ROLE_BUILDING_MANAGER, ROLE_SITE_MANAGER
from ..services.people import build_cells, save_cells
from ..templating import templates

router = APIRouter()

managers_only = require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)


@router.get("/residents")
def list_residents(
    request: Request,
    q: str = "",
    occ_type: str = "",
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    occupancies = scoping.scoped_occupancies(db, user, active_only=True)
    if occ_type in models.OCC_TYPE_LABELS:
        occupancies = [o for o in occupancies if o.type == occ_type]
    if q.strip():
        needle = q.strip().lower()
        occupancies = [o for o in occupancies if needle in o.user.full_name.lower()]
    apartments = scoping.scoped_apartments(db, user)
    # Yöneticiler de dairede malik/kiracı olabilir — tüm aktif kullanıcılar seçilebilir
    residents = db.scalars(
        select(models.User)
        .where(models.User.is_active.is_(True))
        .order_by(models.User.full_name)
    ).all()
    return templates.TemplateResponse(
        request,
        "residents/list.html",
        {
            "user": user,
            "occupancies": occupancies,
            "apartments": apartments,
            "residents": residents,
            "uninvited": sum(
                1 for u in {o.user_id: o.user for o in occupancies}.values()
                if u.account_status in ("none", "expired")
            ),
            "q_filter": q,
            "occ_type_filter": occ_type if occ_type in models.OCC_TYPE_LABELS else "",
        },
    )


# ---------- Hızlı giriş: bloğun dairelerine tek tabloda malik/kiracı ----------

async def _large_form(request: Request):
    # Büyük bloklarda alan sayısı Starlette'in 1000'lik varsayılanını aşar
    return await request.form(max_fields=20_000)


def _quick_page(request, db, user, block, rows, start_date, status_code=200):
    cells = [c for pair in rows for c in pair]
    return templates.TemplateResponse(
        request,
        "residents/quick.html",
        {
            "user": user, "blocks": scoping.scoped_blocks(db, user), "block": block, "rows": rows,
            "start_date": start_date,
            "error_count": sum(1 for c in cells if c.error),
            "question_count": sum(1 for c in cells if c.options),
        },
        status_code=status_code,
    )


def _quick_block(db: Session, user: models.User, block_id: int | None) -> models.Block | None:
    blocks = scoping.scoped_blocks(db, user)
    if block_id is None:
        return blocks[0] if blocks else None
    for block in blocks:
        if block.id == block_id:
            return block
    raise HTTPException(403, "Bu bloğa erişim yetkiniz yok.")


@router.get("/residents/quick")
def quick_entry(
    request: Request,
    block_id: int | None = None,
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    block = _quick_block(db, user, block_id)
    rows = build_cells(block.apartments, user) if block else []
    return _quick_page(request, db, user, block, rows, date.today().isoformat())


@router.post("/residents/quick")
def save_quick_entry(
    request: Request,
    form=Depends(_large_form),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    try:
        block_id = int(form.get("block_id", ""))
        start = date.fromisoformat(form.get("start_date", ""))
    except ValueError:
        raise HTTPException(400, "Blok veya başlangıç tarihi geçersiz")
    block = _quick_block(db, user, block_id)
    rows = build_cells(block.apartments, user)
    result = save_cells(db, user, rows, form, start)
    if result is None:
        return _quick_page(request, db, user, block, rows, start.isoformat(), status_code=422)
    if not result["placed"]:
        msg = f"{result['phones']} telefon güncellendi" if result["phones"] else "Değişiklik yok"
        return RedirectResponse(f"/residents/quick?block_id={block.id}&msg={msg}", status_code=303)
    msg = f"{block.name}: {result['placed']} kayıt eklendi ({result['created']} yeni kişi)"
    return RedirectResponse(f"/invites?msg={msg}", status_code=303)


@router.post("/residents/add")
def add_occupancy(
    apartment_id: int = Form(...),
    user_id: int = Form(...),
    occ_type: str = Form(...),
    start_date: str = Form(...),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    apartment = db.get(models.Apartment, apartment_id)
    if apartment is None:
        raise HTTPException(404, "Daire bulunamadı")
    if not scoping.can_access_apartment(db, user, apartment):
        raise HTTPException(403, "Bu daireye erişim yetkiniz yok.")
    if occ_type not in models.OCC_TYPE_LABELS:
        raise HTTPException(400, "Geçersiz tip")
    if apartment._active_by_type(occ_type):
        label = models.OCC_TYPE_LABELS[occ_type]
        return RedirectResponse(
            f"/residents?err=Bu dairede zaten aktif bir {label} kaydı var", status_code=303
        )
    db.add(
        models.Occupancy(
            apartment_id=apartment_id,
            user_id=user_id,
            type=occ_type,
            start_date=date.fromisoformat(start_date),
        )
    )
    db.commit()
    return RedirectResponse("/residents?msg=Kayıt eklendi", status_code=303)


@router.post("/residents/{occupancy_id}/end")
def end_occupancy(
    occupancy_id: int,
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    occupancy = db.get(models.Occupancy, occupancy_id)
    if occupancy is None:
        raise HTTPException(404, "Kayıt bulunamadı")
    if not scoping.can_access_apartment(db, user, occupancy.apartment):
        raise HTTPException(403, "Bu daireye erişim yetkiniz yok.")
    occupancy.end_date = date.today()
    db.commit()
    return RedirectResponse("/residents?msg=Kayıt sonlandırıldı", status_code=303)
