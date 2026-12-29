"""Finans sayfalarında site / blok süzgeci."""
import re
from datetime import date, timedelta
from decimal import Decimal
from html import unescape

import pytest
from sqlalchemy import select

from app import models


def login(client, email):
    client.cookies.clear()
    client.post("/login", data={"email": email, "password": "test1234"})


@pytest.fixture()
def places(db_session, seed_data):
    """Yöneticinin iki sitesi: Test Sitesi (A, B) ve İkinci (C). Her blokta adı bloktan gelen kayıtlar."""
    db = db_session
    site2 = models.Site(name="İkinci & Site", managers=[seed_data["admin"]])
    db.add(site2)
    db.flush()
    block_c = models.Block(site_id=site2.id, name="C")
    db.add(block_c)
    db.flush()
    flat_c = models.Apartment(block_id=block_c.id, floor_no=1, number="1")
    db.add(flat_c)
    db.flush()
    late = date.today() - timedelta(days=100)
    debts = {}
    for key, flat in (("A", seed_data["apartments"][0]), ("B", seed_data["apartments"][2]), ("C", flat_c)):
        debts[key] = models.Debt(apartment_id=flat.id, description=f"kayit-{key}", amount=Decimal("1000"), due_date=late)
        db.add(debts[key])
        db.flush()
        db.add(models.Payment(debt_id=debts[key].id, amount=Decimal("10"), paid_at=date.today(), method="cash"))
    a, b = seed_data["block_a"], seed_data["block_b"]
    for key, site_id, block_id in (("A", a.site_id, a.id), ("B", b.site_id, b.id), ("C", site2.id, block_c.id),
                                   ("T", a.site_id, None)):  # T: tüm site
        db.add(models.Expense(site_id=site_id, block_id=block_id, category=f"gider-{key}", amount=Decimal("7"),
                              expense_date=date.today(), description=f"kayit-{key}"))
        db.add(models.DuesDefinition(site_id=site_id, block_id=block_id, period={"A": "2031-01", "B": "2031-02", "C": "2031-03", "T": "2031-04"}[key],
                                     amount=Decimal("1"), due_date=late))
    db.commit()
    return {"site1": a.site_id, "site2": site2.id, "A": a.id, "B": b.id, "C": block_c.id, "debts": debts}


def seen(client, path, **params):
    text = client.get(path, params=params or None).text
    text = text.replace("2031-01", "kayit-A").replace("2031-02", "kayit-B").replace("2031-03", "kayit-C").replace("2031-04", "kayit-T")
    return "".join(sorted(set(re.findall(r"kayit-([ABCT])", text))))


@pytest.mark.parametrize("path,everything,site1,block_a", [
    ("/debts", "ABC", "AB", "A"),
    ("/payments", "ABC", "AB", "A"),
    ("/expenses", "ABCT", "ABT", "A"),  # blokta yalnız o bloğa girilen gider
    ("/dues", "ABCT", "ABT", "AT"),  # tüm siteye tanımlı aidat bloğu da ilgilendirir
    ("/reports", "ABC", "AB", "A"),
    ("/reports/export/debts", "ABC", "AB", "A"),
    ("/reports/export/payments", "ABC", "AB", "A"),
    ("/reports/export/expenses", "ABCT", "ABT", "A"),
])
def test_pages_filter_by_place(client, seed_data, places, path, everything, site1, block_a):
    login(client, "admin@test")
    dates = {"start": "2020-01-01"} if path.startswith("/reports") else {}
    assert seen(client, path, **dates) == everything
    assert seen(client, path, site_id=places["site1"], block_id="", **dates) == site1
    assert seen(client, path, site_id=places["site1"], block_id=places["A"], **dates) == block_a
    assert seen(client, path, block_id=places["A"], **dates) == block_a
    assert "A" not in seen(client, path, site_id=places["site2"], block_id=places["A"], **dates)  # eski blok düşer


def test_report_totals_follow_place(client, seed_data, places):
    login(client, "admin@test")
    def expense_total(**params):
        return re.search(r"Toplam Gider</div>\s*<div[^>]*>([\d,.]+) ₺", client.get("/reports", params=params).text).group(1)

    assert expense_total() == "28,00"
    assert expense_total(site_id=places["site1"]) == "21,00"
    assert expense_total(site_id=places["site2"]) == "7,00"
    page = client.get("/reports", params={"block_id": places["A"]}).text
    assert re.search(r"Toplam Gider</div>\s*<div[^>]*>7,00 ₺", page) and "dahil değildir" in page
    links = [unescape(x) for x in re.findall(r'href="(/reports/export/[^"]+)"', page)]
    assert len(links) == 3 and all(f"block_id={places['A']}" in x for x in links)


def test_links_keep_place(client, seed_data, places):
    login(client, "admin@test")
    page = client.get("/debts", params={"block_id": places["A"], "status": "partial", "q": "a & b"}).text
    links = [unescape(x) for x in re.findall(r'href="(/debts\?[^"]+)"', page)]
    assert len(links) >= 9 and all(f"block_id={places['A']}" in x and "a+%26+b" in x.replace("%20", "+") for x in links)
    sort = unescape(re.search(r'href="(/payments\?[^"]+)"', client.get("/payments", params={"block_id": places["A"]}).text).group(1))
    assert seen(client, sort) == "A"


def test_bulk_late_fee_follows_place(client, db_session, seed_data, places):
    login(client, "admin@test")
    r = client.post("/debts/late-fees/apply", data={"site_id": places["site1"], "block_id": places["A"]}, follow_redirects=False)
    assert f"block_id={places['A']}" in r.headers["location"]
    fees = db_session.scalars(select(models.Debt.source_debt_id).where(models.Debt.source_debt_id.is_not(None))).all()
    assert fees == [places["debts"]["A"].id]


def test_foreign_place_rejected_and_choices(client, db_session, seed_data, places):
    foreign = models.Site(name="Yabancı")
    db_session.add(foreign)
    db_session.flush()
    block = models.Block(site_id=foreign.id, name="Y")
    db_session.add(block)
    db_session.commit()
    login(client, "admin@test")
    for path in ("/debts", "/payments", "/expenses", "/dues", "/reports", "/reports/export/debts"):
        assert client.get(path, params={"site_id": foreign.id}).status_code == 403
        assert client.get(path, params={"block_id": block.id}).status_code == 403
        assert client.get(path, params={"site_id": "x"}).status_code == 403
    page = client.get("/debts", params={"site_id": places["site2"]}).text
    select_html = re.search(r'<select[^>]*name="block_id".*?</select>', page, re.S).group()
    assert ">C<" in select_html and ">A<" not in select_html

    for email in ("manager@test", "resident@test"):  # tek yeri olan için seçim yok
        login(client, email)
        page = client.get("/debts", params={"site_id": foreign.id})
        assert page.status_code == 200 and "yer-secimi" not in page.text
