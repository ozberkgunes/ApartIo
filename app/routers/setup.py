"""Kurulum sihirbazı (/setup) ve daire tipleri ayar sayfası (/unit-types). Yalnız site yöneticisi."""

from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import require_role
from ..database import get_db
from ..models import ROLE_SITE_MANAGER
from ..services import setup as setup_service
from ..services import unit_types as type_service
from ..templating import templates

router = APIRouter()
site_manager_only = require_role(ROLE_SITE_MANAGER)


@router.get("/setup")
def setup_wizard(request: Request, user: models.User = Depends(site_manager_only)):
    return templates.TemplateResponse(
        request, "setup/wizard.html", {"user": user, "common_types": type_service.COMMON_TYPES}
    )


@router.post("/setup")
def save_setup(
    data: dict = Body(...),
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    try:
        result = setup_service.create_site(db, data, user)
    except setup_service.SetupError as exc:
        return JSONResponse({"step": exc.step, "error": str(exc)}, status_code=422)
    msg = f"{result.site.name} kuruldu: {result.flat_count} daire"
    if result.debt_count:
        msg += f", {result.debt_count} aidat borcu"
    msg += ". Şimdi sakinleri girebilirsiniz."
    return {"redirect": f"/residents/quick?block_id={result.first_block.id}&msg={quote(msg)}"}


def _types_page(request, db, user, site, rows=None, error=None):
    counts = type_service.flat_counts(db, site.id) if site else {}
    if rows is None and site:
        rows = [
            {"id": t.id, "name": t.name, "saved_name": t.name, "count": counts.get(t.name, 0),
             "amount": "" if t.dues_amount is None else f"{t.dues_amount:f}".replace(".", ",").removesuffix(",00")}
            for t in type_service.site_types(db, site.id)
        ]
    return templates.TemplateResponse(
        request,
        "structure/unit_types.html",
        {
            "user": user, "site": site, "rows": rows or [], "error": error,
            "sites": scoping.scoped_sites(db, user),
            "untyped": counts.get(None, 0), "common_types": type_service.COMMON_TYPES,
        },
        status_code=422 if error else 200,
    )


def _site(db: Session, user: models.User, site_id: int) -> models.Site:
    site = db.get(models.Site, site_id)
    if site is None:
        raise HTTPException(404, "Site bulunamadı")
    scoping.check_site(db, user, site_id)
    return site


@router.get("/unit-types")
def list_unit_types(
    request: Request,
    site_id: int | None = None,
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    if site_id is not None:
        site = _site(db, user, site_id)
    else:
        site = next(iter(scoping.scoped_sites(db, user)), None)
    return _types_page(request, db, user, site)


async def _type_form(request: Request):
    return await request.form()


@router.post("/unit-types/save")
def save_unit_types(
    request: Request,
    form=Depends(_type_form),
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    raw_site = str(form.get("site_id") or "")
    site = _site(db, user, int(raw_site) if raw_site.isdigit() else 0)
    existing = {str(t.id): t for t in type_service.site_types(db, site.id)}
    counts = type_service.flat_counts(db, site.id)
    rows, names, error = [], set(), None
    for type_id, name, amount in zip(form.getlist("type_id"), form.getlist("name"), form.getlist("amount")):
        saved = existing.get(type_id)
        name = " ".join(name.split())
        if not name and saved is None and not amount.strip():
            continue
        row = {"id": saved.id if saved else "", "name": name, "amount": amount.strip(),
               "saved_name": saved.name if saved else "", "count": counts.get(saved.name, 0) if saved else 0}
        rows.append(row)
        try:
            row["value"] = type_service.parse_dues(amount)
            if not name:
                raise ValueError("Tip adı boş olamaz")
            if len(name) > type_service.NAME_MAX:
                raise ValueError(f"Tip adı en çok {type_service.NAME_MAX} karakter olabilir")
            if name in names:
                raise ValueError("Bu tip listede iki kez var")
        except ValueError as exc:
            row["error"] = str(exc)
            error = "Henüz kaydedilmedi. İşaretli satırları düzeltin."
        names.add(name)
    # Listede gelmeyen kayıtlı tip (başka sekmede eklenmiş olabilir) adıyla çakışmamalı
    sent = {row["id"] for row in rows}
    for other in existing.values():
        if other.id not in sent and other.name in names:
            error = f"{other.name} zaten kayıtlı. Sayfayı yenileyip tekrar deneyin."
    if error:
        return _types_page(request, db, user, site, rows, error)

    renamed = [(existing[str(r["id"])], r["name"]) for r in rows if r["id"] and r["name"] != r["saved_name"]]
    # İki tipin adı yer değiştirebilir: önce geçici ada alınır
    for unit_type, _ in renamed:
        type_service.rename_type(db, unit_type, f"~{unit_type.id}")
    db.flush()
    for unit_type, name in renamed:
        type_service.rename_type(db, unit_type, name)
    for row in rows:
        if row["id"]:
            existing[str(row["id"])].dues_amount = row["value"]
        else:
            db.add(models.UnitType(site_id=site.id, name=row["name"], dues_amount=row["value"]))
    db.commit()
    return RedirectResponse(f"/unit-types?site_id={site.id}&msg=Daire tipleri kaydedildi", status_code=303)


@router.post("/unit-types/{type_id}/delete")
def delete_unit_type(
    type_id: int,
    user: models.User = Depends(site_manager_only),
    db: Session = Depends(get_db),
):
    unit_type = db.get(models.UnitType, type_id)
    if unit_type is None:
        raise HTTPException(404, "Daire tipi bulunamadı")
    site_id, name = unit_type.site_id, unit_type.name
    scoping.check_site(db, user, site_id)
    used = type_service.flat_counts(db, site_id).get(name, 0)
    if used:
        return RedirectResponse(
            f"/unit-types?site_id={site_id}&err={quote(f'{name} tipi {used} dairede kullanılıyor, silinemez')}", status_code=303
        )
    db.delete(unit_type)
    db.commit()
    return RedirectResponse(f"/unit-types?site_id={site_id}&msg={quote(f'{name} silindi')}", status_code=303)
