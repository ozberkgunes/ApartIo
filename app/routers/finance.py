from datetime import date
from decimal import Decimal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, scoping
from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import OWNER_BILLED_CATEGORIES, ROLE_BUILDING_MANAGER, ROLE_SITE_MANAGER
from ..place_filter import PlaceFilter, place_from_form, place_from_query
from ..services import finance as finance_service
from ..services import notify as notify_service
from ..templating import templates
from .dues import parse_amount, parse_scope, scope_options

router = APIRouter()

managers_only = require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)


def _occupant_name(apartment: models.Apartment) -> str:
    occupancy = apartment.tenant or apartment.owner
    return occupancy.user.full_name if occupancy else ""


def _matches_apartment(q: str, apartment: models.Apartment) -> bool:
    needle = q.strip().lower()
    return needle in apartment.label.lower() or needle in _occupant_name(apartment).lower()


# ---------- Borçlar ----------

@router.get("/debts")
def list_debts(
    request: Request,
    status: str = "",
    category: str = "",
    timing: str = "",
    q: str = "",
    place: PlaceFilter = Depends(place_from_query),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    debts = [d for d in scoping.scoped_debts(db, user) if place.has_flat(d.apartment)]
    if status in models.DEBT_STATUS_LABELS:
        debts = [d for d in debts if d.status == status]
    if category in models.DEBT_CATEGORY_LABELS:
        debts = [d for d in debts if d.category == category]
    if timing == "active":
        debts = [d for d in debts if not d.is_future]
    elif timing == "future":
        debts = [d for d in debts if d.is_future]
    if q.strip():
        debts = [d for d in debts if _matches_apartment(q, d.apartment)]
    apartments = (
        scoping.scoped_apartments(db, user) if user.role in models.MANAGER_ROLES else []
    )
    options = scope_options(db, user) if user.role == ROLE_SITE_MANAGER else []
    late_fees = {d.id: fee for d in debts if (fee := finance_service.late_fee_billable(d)) > 0}
    return templates.TemplateResponse(
        request,
        "finance/debts.html",
        {
            "user": user,
            "debts": debts,
            "apartments": apartments,
            "status_filter": status,
            "category_filter": category,
            "timing_filter": timing,
            "q_filter": q,
            "category_labels": models.DEBT_CATEGORY_LABELS,
            "scope_options": options,
            "late_fees": late_fees,
            "yer": place,
        },
    )


def _validated_category(category: str) -> str:
    if category not in models.DEBT_CATEGORY_LABELS:
        raise HTTPException(400, "Geçersiz borç kategorisi")
    return category


@router.post("/debts/new")
def create_debt(
    apartment_id: int = Form(...),
    description: str = Form(...),
    amount: str = Form(...),
    due_date: str = Form(...),
    category: str = Form(models.DEBT_CAT_OTHER),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    apartment = db.get(models.Apartment, apartment_id)
    if apartment is None:
        raise HTTPException(404, "Daire bulunamadı")
    scoping.check_manages(db, user, apartment)
    category = _validated_category(category)
    db.add(
        models.Debt(
            apartment_id=apartment_id,
            description=description.strip(),
            amount=parse_amount(amount),
            due_date=date.fromisoformat(due_date),
            category=category,
            bill_to_owner=category in OWNER_BILLED_CATEGORIES,
        )
    )
    db.commit()
    return RedirectResponse("/debts?msg=Borç kaydedildi", status_code=303)


@router.post("/debts/bulk")
def create_bulk_debts(
    scope: str = Form(""),
    category: str = Form(...),
    amount: str = Form(...),
    amount_mode: str = Form("fixed"),  # fixed: daire başına | per_m2: m² başına birim fiyat
    due_date: str = Form(...),
    description: str = Form(...),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    if user.role == ROLE_BUILDING_MANAGER:
        if user.block is None:
            raise HTTPException(403, "Size atanmış bir blok yok.")
        block_id = user.block_id
        site_id = user.block.site_id
    else:
        site_id, block_id = parse_scope(db, user, scope)
    category = _validated_category(category)
    value = parse_amount(amount)
    if amount_mode not in ("fixed", "per_m2"):
        raise HTTPException(400, "Geçersiz tutar tipi")

    q = select(models.Apartment).join(models.Block)
    if block_id:
        q = q.where(models.Apartment.block_id == block_id)
    else:
        q = q.where(models.Block.site_id == site_id)
    apartments = list(db.scalars(q))

    bill_to_owner = category in OWNER_BILLED_CATEGORIES
    parsed_due = date.fromisoformat(due_date)
    created: list[models.Debt] = []
    skipped_no_area = 0
    for apartment in apartments:
        if amount_mode == "per_m2":
            if not apartment.area_m2:
                skipped_no_area += 1
                continue
            debt_amount = (value * Decimal(str(apartment.area_m2))).quantize(Decimal("0.01"))
        else:
            debt_amount = value
        debt = models.Debt(
            apartment_id=apartment.id,
            description=description.strip(),
            amount=debt_amount,
            due_date=parsed_due,
            category=category,
            bill_to_owner=bill_to_owner,
        )
        db.add(debt)
        created.append(debt)
    db.commit()

    responsible_ids = {
        uid
        for debt in created
        if (uid := notify_service.responsible_user_id(debt.apartment, debt.bill_to_owner))
    }
    if responsible_ids:
        notify_service.notify(
            db,
            responsible_ids,
            f"Yeni borç: {models.DEBT_CATEGORY_LABELS[category]}",
            f"{description.strip()} — borcunuz oluşturuldu.",
            link="/debts",
        )
    msg = f"{len(created)} daireye borç oluşturuldu"
    if skipped_no_area:
        msg += f" ({skipped_no_area} daire m² bilgisi olmadığından atlandı)"
    return RedirectResponse(f"/debts?msg={msg}", status_code=303)


@router.post("/debts/late-fees/apply")
def apply_late_fees_bulk(
    place: PlaceFilter = Depends(place_from_form),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    # Yöneticinin kendi oturduğu ama yönetmediği daireler işleme girmez
    managed = {b.id for b in scoping.scoped_blocks(db, user)}
    debts = [d for d in scoping.scoped_debts(db, user) if d.apartment.block_id in managed and place.has_flat(d.apartment)]
    created = finance_service.apply_late_fees(db, debts)
    responsible_ids = {
        uid
        for fee in created
        if (uid := notify_service.responsible_user_id(fee.apartment, fee.bill_to_owner))
    }
    if responsible_ids:
        notify_service.notify(
            db,
            responsible_ids,
            "Gecikme tazminatı tahakkuku",
            "Vadesi geçen borçlarınıza gecikme tazminatı tahakkuk ettirildi (KMK m.20, aylık %5).",
            link="/debts",
        )
    if not created:
        return RedirectResponse(f"/debts?{urlencode(place.params)}&msg=Tahakkuk edilecek gecikme tazminatı yok", status_code=303)
    return RedirectResponse(
        f"/debts?{urlencode(place.params)}&msg={len(created)} borca gecikme tazminatı tahakkuk ettirildi", status_code=303
    )


@router.get("/debts/{debt_id}")
def debt_detail(
    debt_id: int,
    request: Request,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    debt = db.get(models.Debt, debt_id)
    if debt is None:
        raise HTTPException(404, "Borç bulunamadı")
    if not scoping.can_access_apartment(db, user, debt.apartment):
        raise HTTPException(403, "Bu borca erişim yetkiniz yok.")
    return templates.TemplateResponse(
        request,
        "finance/debt_detail.html",
        {
            "user": user,
            "debt": debt,
            "can_manage": scoping.manages_block(db, user, debt.apartment.block),
            "late_fee_accrued": finance_service.late_fee_accrued(debt),
            "late_fee_billed": finance_service.late_fee_billed(debt),
            "late_fee_billable": finance_service.late_fee_billable(debt),
        },
    )


@router.post("/debts/{debt_id}/late-fee")
def apply_late_fee(
    debt_id: int,
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    debt = db.get(models.Debt, debt_id)
    if debt is None:
        raise HTTPException(404, "Borç bulunamadı")
    scoping.check_manages(db, user, debt.apartment)
    fee = finance_service.apply_late_fee(db, debt)
    if fee is None:
        return RedirectResponse(
            f"/debts/{debt_id}?err=Tahakkuk edilecek gecikme tazminatı yok", status_code=303
        )
    if uid := notify_service.responsible_user_id(fee.apartment, fee.bill_to_owner):
        notify_service.notify(
            db,
            [uid],
            "Gecikme tazminatı tahakkuku",
            f"{debt.description} borcunuza {fee.amount} ₺ gecikme tazminatı "
            "tahakkuk ettirildi (KMK m.20, aylık %5).",
            link=f"/debts/{fee.id}",
        )
    return RedirectResponse(
        f"/debts/{debt_id}?msg=Gecikme tazminatı tahakkuk ettirildi", status_code=303
    )


@router.post("/debts/{debt_id}/pay")
def record_payment(
    debt_id: int,
    amount: str = Form(...),
    method: str = Form("cash"),
    paid_at: str = Form(...),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    debt = db.get(models.Debt, debt_id)
    if debt is None:
        raise HTTPException(404, "Borç bulunamadı")
    scoping.check_manages(db, user, debt.apartment)
    try:
        value = parse_amount(amount)
    except HTTPException as exc:
        return RedirectResponse(f"/debts/{debt_id}?err={exc.detail}", status_code=303)
    db.add(
        models.Payment(
            debt_id=debt_id,
            amount=value,
            method=method,
            paid_at=date.fromisoformat(paid_at),
            received_by=user.id,
        )
    )
    db.commit()
    db.refresh(debt)
    finance_service.update_debt_status(db, debt)
    return RedirectResponse(f"/debts/{debt_id}?msg=Tahsilat kaydedildi", status_code=303)


@router.post("/debts/{debt_id}/delete")
def delete_debt(
    debt_id: int,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    debt = db.get(models.Debt, debt_id)
    if debt is None:
        raise HTTPException(404, "Borç bulunamadı")
    scoping.check_manages(db, user, debt.apartment)
    if debt.payments:
        return RedirectResponse(
            "/debts?err=Tahsilatı olan borç silinemez; önce tahsilatlarını silin",
            status_code=303,
        )
    db.delete(debt)
    db.commit()
    return RedirectResponse("/debts?msg=Borç silindi", status_code=303)


# ---------- Tahsilatlar (Gelir) ----------

def _parse_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Geçersiz tarih")


# ---------- Daire Hesap Ekstresi ----------

@router.get("/apartments/{apartment_id}/statement")
def apartment_statement(
    apartment_id: int,
    request: Request,
    start: str = "",
    end: str = "",
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    apartment = db.get(models.Apartment, apartment_id)
    if apartment is None:
        raise HTTPException(404, "Daire bulunamadı")
    if not scoping.can_access_apartment(db, user, apartment):
        raise HTTPException(403, "Bu daireye erişim yetkiniz yok.")
    start_date, end_date = _parse_date(start), _parse_date(end)
    if start_date and end_date and start_date > end_date:
        start_date, end_date = end_date, start_date
    statement = finance_service.apartment_statement(apartment, start_date, end_date)
    return templates.TemplateResponse(
        request,
        "finance/statement.html",
        {
            "user": user,
            "apartment": apartment,
            "statement": statement,
            "start": start,
            "end": end,
        },
    )


@router.get("/payments")
def list_payments(
    request: Request,
    q: str = "",
    start: str = "",
    end: str = "",
    sort: str = "",
    place: PlaceFilter = Depends(place_from_query),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    start_date, end_date = _parse_date(start), _parse_date(end)
    if start_date and end_date and start_date > end_date:
        start_date, end_date = end_date, start_date
    payments = [p for p in scoping.scoped_payments(db, user) if place.has_flat(p.debt.apartment)]
    if start_date:
        payments = [p for p in payments if p.paid_at >= start_date]
    if end_date:
        payments = [p for p in payments if p.paid_at <= end_date]
    if q.strip():
        payments = [p for p in payments if _matches_apartment(q, p.debt.apartment)]
    if sort == "asc":
        payments = list(reversed(payments))
    return templates.TemplateResponse(
        request,
        "finance/payments.html",
        {
            "user": user,
            "payments": payments,
            "q_filter": q,
            "start": start,
            "end": end,
            "sort": sort,
            "yer": place,
        },
    )


@router.post("/payments/{payment_id}/delete")
def delete_payment(
    payment_id: int,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    payment = db.get(models.Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Tahsilat bulunamadı")
    debt = payment.debt
    scoping.check_manages(db, user, debt.apartment)
    db.delete(payment)
    db.commit()
    db.refresh(debt)
    finance_service.update_debt_status(db, debt)
    return RedirectResponse("/payments?msg=Tahsilat silindi", status_code=303)


# ---------- Giderler ----------

@router.get("/expenses")
def list_expenses(
    request: Request,
    place: PlaceFilter = Depends(place_from_query),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    expenses = [e for e in scoping.scoped_expenses(db, user) if place.has_record(e)]
    options = scope_options(db, user) if user.role == ROLE_SITE_MANAGER else []
    return templates.TemplateResponse(
        request,
        "finance/expenses.html",
        {"user": user, "expenses": expenses, "scope_options": options, "yer": place},
    )


@router.post("/expenses/new")
def create_expense(
    scope: str = Form(""),
    category: str = Form(...),
    amount: str = Form(...),
    expense_date: str = Form(...),
    description: str = Form(""),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    if user.role == ROLE_BUILDING_MANAGER:
        if user.block is None:
            raise HTTPException(403, "Size atanmış bir blok yok.")
        site_id, block_id = user.block.site_id, user.block_id
    else:
        site_id, block_id = parse_scope(db, user, scope)
    db.add(
        models.Expense(
            site_id=site_id,
            block_id=block_id,
            category=category.strip(),
            amount=parse_amount(amount),
            expense_date=date.fromisoformat(expense_date),
            description=description.strip() or None,
            created_by=user.id,
        )
    )
    db.commit()
    return RedirectResponse("/expenses?msg=Gider kaydedildi", status_code=303)


@router.post("/expenses/{expense_id}/delete")
def delete_expense(
    expense_id: int,
    user: models.User = Depends(require_role(ROLE_SITE_MANAGER)),
    db: Session = Depends(get_db),
):
    expense = db.get(models.Expense, expense_id)
    if expense is None:
        raise HTTPException(404, "Gider bulunamadı")
    scoping.check_site(db, user, expense.site_id)
    db.delete(expense)
    db.commit()
    return RedirectResponse("/expenses?msg=Gider silindi", status_code=303)
