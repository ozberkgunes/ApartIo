"""Borç, tahsilat, gider ve sabit aidat formlarındaki tutar kutuları."""
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import models
from app.services.unit_types import parse_dues

FORMS = ["dues", "debt", "bulk", "expense", "payment"]


def send(client, db, seed, form, amount):
    """Formu gönderir; (yanıt, kaydın modeli) döner."""
    client.post("/login", data={"email": "admin@test", "password": "test1234"})
    site, day = f"site:{seed['site'].id}", "2026-07-31"
    if form == "payment":
        debt = models.Debt(apartment_id=seed["apartments"][0].id, description="x", amount=Decimal("5000"),
                           due_date=seed["dues"].due_date, category="diger")
        db.add(debt)
        db.commit()
        url, model, data = f"/debts/{debt.id}/pay", models.Payment, {"paid_at": day}
    else:
        url, model, data = {
            "dues": ("/dues/new", models.DuesDefinition, {"scope": site, "period": "2026-08", "due_date": day}),
            "debt": ("/debts/new", models.Debt,
                     {"apartment_id": seed["apartments"][0].id, "description": "x", "due_date": day}),
            "bulk": ("/debts/bulk", models.Debt,
                     {"scope": site, "category": "demirbas", "description": "x", "due_date": day}),
            "expense": ("/expenses/new", models.Expense, {"scope": site, "category": "Diğer", "expense_date": day}),
        }[form]
    before = db.scalar(select(func.count()).select_from(model))
    response = client.post(url, data=data | {"amount": amount}, follow_redirects=False)
    db.expire_all()
    return response, model, before


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("raw,expected", [("1.500", "1500"), ("1.500,50", "1500.50"), ("750", "750"), ("750.00", "750")])
def test_amount_saved_as_typed(client, db_session, seed_data, form, raw, expected):
    response, model, _ = send(client, db_session, seed_data, form, raw)
    assert response.status_code == 303 and "err=" not in response.headers["location"]
    assert db_session.scalar(select(model.amount).order_by(model.id.desc()).limit(1)) == Decimal(expected)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("raw", ["-5", "0", "abc", "NaN", "1.50.0", "0.125", "99999999999"])
def test_bad_amount_not_saved(client, db_session, seed_data, form, raw):
    response, model, before = send(client, db_session, seed_data, form, raw)
    if form == "payment":  # tahsilatta kullanıcı borç sayfasında kalır
        assert response.status_code == 303 and "err=" in response.headers["location"]
    else:
        assert response.status_code == 400
    assert db_session.scalar(select(func.count()).select_from(model)) == before


def test_large_expense_allowed(client, db_session, seed_data):
    send(client, db_session, seed_data, "expense", "12.500.000")
    assert db_session.scalar(select(models.Expense.amount)) == Decimal("12500000")


def test_leading_zero_is_not_a_thousands_group():
    with pytest.raises(ValueError):
        parse_dues("0.125")
