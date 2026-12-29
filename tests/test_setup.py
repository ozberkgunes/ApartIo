"""Kurulum sihirbazı, daire tipleri sayfası ve tipe göre aidat."""
import copy
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import models
from app.services.unit_types import parse_dues


def login(client, email="admin@test"):
    client.post("/login", data={"email": email, "password": "test1234"})


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def flats(*types, floor=1, first=1):
    return [{"floor": floor, "number": str(first + i), "type": t} for i, t in enumerate(types)]


SETUP = {
    "site": {"name": "Demo Sitesi", "address": "Demo Mah."},
    "types": [{"name": "2+1", "amount": "1.500"}, {"name": "3+1", "amount": "2000,50"}, {"name": "Kapıcı Dairesi", "amount": "0"}],
    "blocks": [
        {"name": "A Blok", "flats": flats("Kapıcı Dairesi", floor=0) + flats("2+1", "2+1", "3+1", first=2)},
        {"name": "B Blok", "flats": flats("3+1", "2+1")},
    ],
    "dues": {"period": "2027-01", "due_date": "2027-01-31", "generate": True},
}


@pytest.mark.parametrize("raw,expected", [
    ("1500", "1500"), ("1.500", "1500"), ("1.500,50", "1500.50"), ("1500,5", "1500.5"), ("1500.50", "1500.50"),
    ("12.500 ₺", "12500"), ("0", "0"), ("", None), (None, None),
])
def test_parse_dues(raw, expected):
    assert parse_dues(raw) == (None if expected is None else Decimal(expected))


@pytest.mark.parametrize("raw", ["abc", "-5", "1,5,0", "1.50.0", "NaN", "1e5", "99999999999"])
def test_parse_dues_rejects(raw):
    with pytest.raises(ValueError):
        parse_dues(raw)


def test_wizard_creates_everything(client, db_session, seed_data):
    login(client)
    assert client.get("/setup").status_code == 200
    r = client.post("/setup", json=SETUP)
    assert r.status_code == 200
    site = db_session.scalar(select(models.Site).where(models.Site.name == "Demo Sitesi"))
    assert [(b.name, len(b.apartments)) for b in sorted(site.blocks, key=lambda b: b.name)] == [("A Blok", 4), ("B Blok", 2)]
    types = {t.name: t.dues_amount for t in db_session.scalars(select(models.UnitType))}
    assert types == {"2+1": Decimal("1500"), "3+1": Decimal("2000.50"), "Kapıcı Dairesi": Decimal("0")}
    debts = db_session.scalars(select(models.Debt)).all()
    assert sorted(d.amount for d in debts) == [Decimal("1500")] * 3 + [Decimal("2000.50")] * 2
    assert all(d.apartment.block.site_id == site.id for d in debts)
    assert client.get(r.json()["redirect"]).status_code == 200


def test_wizard_without_dues_or_debts(client, db_session, seed_data):
    login(client)
    before = count(db_session, models.DuesDefinition)
    data = copy.deepcopy(SETUP)
    data["dues"] = None
    data["types"][0]["amount"] = ""
    assert client.post("/setup", json=data).status_code == 200
    assert count(db_session, models.DuesDefinition) == before
    data["site"]["name"], data["types"][0]["amount"] = "Demo 2", "10"
    data["dues"] = {"period": "2027-01", "due_date": "2027-01-31", "generate": False}
    assert client.post("/setup", json=data).status_code == 200
    assert count(db_session, models.DuesDefinition) == before + 2
    assert count(db_session, models.Debt) == 0


def _set(path, value):
    def change(data):
        for key in path[:-1]:
            data = data[key]
        data[path[-1]] = value
    return change


@pytest.mark.parametrize("change,step", [
    (_set(["site", "name"], "  "), 0),
    (_set(["site", "name"], "test sitesi"), 0),
    (_set(["site"], None), 0),
    (_set(["blocks"], []), 1),
    (_set(["blocks", 1, "name"], "a blok"), 1),
    (_set(["blocks", 0, "flats"], []), 2),
    (_set(["blocks", 0, "flats", 1, "number"], "1"), 2),
    (_set(["blocks", 0, "flats", 1, "type"], "9+9"), 2),
    (_set(["blocks", 0, "flats", 1, "floor"], "bir"), 2),
    (_set(["types", 1, "name"], "2+1"), 2),
    (_set(["types", 0, "amount"], "abc"), 3),
    (_set(["types", 0, "amount"], ""), 3),
    (_set(["dues", "period"], "2027-13"), 3),
    (_set(["dues", "due_date"], ""), 3),
])
def test_wizard_errors_save_nothing(client, db_session, seed_data, change, step):
    login(client)
    data = copy.deepcopy(SETUP)
    change(data)
    before = [count(db_session, m) for m in (models.Site, models.Block, models.Apartment, models.UnitType)]
    r = client.post("/setup", json=data)
    assert r.status_code == 422 and r.json()["step"] == step and r.json()["error"]
    assert [count(db_session, m) for m in (models.Site, models.Block, models.Apartment, models.UnitType)] == before


def test_wizard_double_submit_creates_one_site(client, db_session, seed_data):
    login(client)
    assert client.post("/setup", json=SETUP).status_code == 200
    assert client.post("/setup", json=SETUP).status_code == 422
    assert count(db_session, models.Site) == 2


@pytest.mark.parametrize("email", ["manager@test", "resident@test"])
def test_only_site_manager(client, seed_data, email):
    login(client, email)
    assert client.get("/setup").status_code == 403
    assert client.post("/setup", json=SETUP).status_code == 403
    assert client.get("/unit-types").status_code == 403
    assert client.post("/unit-types/save", data={"site_id": seed_data["site"].id}).status_code == 403


def test_dashboard_offers_setup_only_without_site(client, db_session, seed_data):
    login(client)
    assert "Kuruluma başla" not in client.get("/").text
    db_session.add(models.User(email="yeni@test", full_name="Y", role="site_manager",
                               password_hash=seed_data["admin"].password_hash))
    for model in (models.DuesDefinition, models.Occupancy, models.Apartment):
        for row in db_session.scalars(select(model)):
            db_session.delete(row)
        db_session.commit()
    seed_data["manager"].block_id = None
    db_session.commit()
    for model in (models.Block, models.Site):
        for row in db_session.scalars(select(model)):
            db_session.delete(row)
        db_session.commit()
    assert "Kuruluma başla" in client.get("/").text
    assert client.get("/unit-types").status_code == 200


def save_types(client, site, *rows):
    return client.post("/unit-types/save", data={
        "site_id": site.id, "type_id": [str(r[0]) for r in rows], "name": [r[1] for r in rows], "amount": [r[2] for r in rows],
    })


def test_unit_types_add_rename_swap_delete(client, db_session, seed_data):
    login(client)
    site, flat = seed_data["site"], seed_data["apartments"][0]
    assert save_types(client, site, ("", "2+1", "1.500"), ("", "3+1", ""), ("", "", "")).status_code == 200
    types = {t.name: t for t in db_session.scalars(select(models.UnitType))}
    assert {n: t.dues_amount for n, t in types.items()} == {"2+1": Decimal("1500"), "3+1": None}
    flat.unit_type = "2+1"
    db_session.commit()
    a, b = types["2+1"].id, types["3+1"].id
    assert save_types(client, site, (a, "3+1", "1500"), (b, "2+1", "9")).status_code == 200
    db_session.expire_all()
    assert flat.unit_type == "3+1" and db_session.get(models.UnitType, a).name == "3+1"
    assert "silinemez" in client.post(f"/unit-types/{a}/delete").text
    client.post(f"/unit-types/{b}/delete")
    assert [t.id for t in db_session.scalars(select(models.UnitType))] == [a]


@pytest.mark.parametrize("rows", [
    [("", "2+1", "abc")], [("", "2+1", "5"), ("", "2+1", "6")], [("", "", "5")], [("", "x" * 25, "5")],
])
def test_unit_types_errors_keep_input(client, db_session, seed_data, rows):
    login(client)
    r = save_types(client, seed_data["site"], *rows)
    assert r.status_code == 422 and "Henüz kaydedilmedi" in r.text and f'value="{rows[0][2]}"' in r.text
    assert count(db_session, models.UnitType) == 0


def _typed(db, seed_data):
    site, (a1, a2, b1, b2) = seed_data["site"], seed_data["apartments"]
    a1.unit_type, a2.unit_type, b1.unit_type = "2+1", "3+1", "2+1"
    db.add_all([models.UnitType(site_id=site.id, name="2+1", dues_amount=Decimal("100")),
                models.UnitType(site_id=site.id, name="3+1", dues_amount=Decimal("150"))])
    db.commit()
    return a1, a2, b1, b2


def test_dues_by_type_and_untouched_debts(client, db_session, seed_data):
    a1, a2, b1, b2 = _typed(db_session, seed_data)
    login(client)
    form = {"scope": f"site:{seed_data['site'].id}", "period": "2027-02", "due_date": "2027-02-28", "mode": "by_type", "generate": "1"}
    r = client.post("/dues/new", data=form)
    assert "3 daireye borç yazıldı" in r.text and "1 dairenin tipi ya da tutarı belli değil" in r.text
    debts = {d.apartment_id: d.amount for d in db_session.scalars(select(models.Debt))}
    assert debts == {a1.id: Decimal("100"), a2.id: Decimal("150"), b1.id: Decimal("100")}
    client.post("/dues/new", data=form)  # ikinci kez basılırsa mükerrer olmaz
    assert count(db_session, models.Debt) == 3
    db_session.scalar(select(models.UnitType).where(models.UnitType.name == "2+1")).dues_amount = Decimal("999")
    db_session.commit()
    db_session.expire_all()
    assert {d.apartment_id: d.amount for d in db_session.scalars(select(models.Debt))} == debts


def test_building_manager_dues_by_type_stays_in_block(client, db_session, seed_data):
    a1, a2, _, _ = _typed(db_session, seed_data)
    login(client, "manager@test")
    client.post("/dues/new", data={"period": "2027-02", "due_date": "2027-02-28", "mode": "by_type", "generate": "1"})
    assert {d.apartment_id for d in db_session.scalars(select(models.Debt))} == {a1.id, a2.id}


def test_fixed_dues_still_work(client, db_session, seed_data):
    login(client)
    form = {"scope": f"site:{seed_data['site'].id}", "period": "2027-02", "due_date": "2027-02-28", "mode": "fixed"}
    assert client.post("/dues/new", data=form | {"amount": ""}).status_code == 400
    assert client.post("/dues/new", data=form | {"amount": "750"}).status_code == 200
    dues = db_session.scalar(select(models.DuesDefinition).where(models.DuesDefinition.period == "2027-02"))
    assert dues.amount == Decimal("750") and dues.unit_type is None
    client.post(f"/dues/{dues.id}/generate")
    assert count(db_session, models.Debt) == 4


def test_flat_form_sets_type_and_site_delete_removes_types(client, db_session, seed_data):
    login(client)
    flat = seed_data["apartments"][0]
    client.post("/apartments/save", data={"apartment_id": flat.id, "block_id": flat.block_id, "floor_no": 1, "number": "1", "unit_type": "4+1"})
    db_session.expire_all()
    assert flat.unit_type == "4+1"
    assert '<option value="4+1" selected>' in client.get(f"/apartments/{flat.id}/edit").text
    empty = models.Site(name="Boş", managers=[seed_data["admin"]])
    db_session.add(empty)
    db_session.flush()
    db_session.add(models.UnitType(site_id=empty.id, name="1+1"))
    db_session.commit()
    client.post(f"/sites/{empty.id}/delete")
    assert db_session.scalar(select(models.UnitType).where(models.UnitType.name == "1+1")) is None
