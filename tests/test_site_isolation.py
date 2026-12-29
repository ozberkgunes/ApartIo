"""Site ayrımı: site yöneticisi yalnız atandığı siteleri, apartman yöneticisi yalnız bloğunu yönetir."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select

from app import models
from app.auth import hash_password
from app.main import app

DAY = "2026-12-31"
PW = hash_password("test1234")


def login(client, user, password="test1234"):
    client.cookies.clear()
    client.headers["X-Pencere"] = "1"  # pencere içerikleri de denetlensin
    r = client.post("/login", data={"email": user.email, "password": password}, follow_redirects=False)
    assert r.status_code == 303


def person(db, key, role="resident", **kw):
    u = models.User(email=f"{key}@test", full_name=f"GIZLI-{key}", phone=None, role=role, password_hash=PW, **kw)
    db.add(u)
    db.flush()
    return u


@pytest.fixture()
def world(db_session, seed_data):
    """seed_data'daki sitenin yanına, her tür kaydı olan yabancı bir site. Adları GIZLI ile başlar."""
    db = db_session
    site = models.Site(name="GIZLI-site")
    db.add(site)
    db.flush()
    block = models.Block(site_id=site.id, name="GIZLI-blok")
    empty = models.Block(site_id=site.id, name="GIZLI-bos")
    db.add_all([block, empty])
    db.flush()
    flat = models.Apartment(block_id=block.id, floor_no=1, number="1")
    free = models.Apartment(block_id=block.id, floor_no=1, number="2")
    db.add_all([flat, free])
    db.flush()
    chief = person(db, "yonetici", "site_manager", managed_sites=[site])
    blocker = person(db, "blokcu", "building_manager", block_id=block.id)
    tenant = person(db, "sakin")
    unplaced = person(db, "dairesiz", site_id=site.id)
    occ = models.Occupancy(apartment_id=flat.id, user_id=tenant.id, type="owner", start_date=date(2026, 1, 1))
    dues = models.DuesDefinition(site_id=site.id, period="2026-11", amount=Decimal("5"), due_date=date(2026, 11, 30))
    debt = models.Debt(apartment_id=flat.id, description="GIZLI-borc", amount=Decimal("1000"),
                       due_date=date.today() - timedelta(days=100))
    staff = models.Staff(site_id=site.id, full_name="GIZLI-personel", title="x")
    ticket = models.Ticket(apartment_id=flat.id, created_by=tenant.id, title="GIZLI-talep", description="x")
    unit = models.UnitType(site_id=site.id, name="GIZLI-tip")
    db.add_all([occ, dues, debt, staff, ticket, unit])
    db.flush()
    rows = {
        "payment": models.Payment(debt_id=debt.id, amount=Decimal("10"), paid_at=date.today(), method="cash"),
        "expense": models.Expense(site_id=site.id, category="GIZLI-gider", amount=Decimal("7"), expense_date=date.today()),
        "work": models.WorkOrder(site_id=site.id, title="GIZLI-is", created_by=chief.id),
        "announcement": models.Announcement(site_id=site.id, title="GIZLI-duyuru", body="x", created_by=chief.id),
        "document": models.Document(site_id=site.id, title="GIZLI-belge", original_name="x", stored_name="yok", is_public=True),
    }
    rows["photo"] = models.TicketPhoto(ticket_id=ticket.id, stored_name="yok", size=1)
    db.add_all(rows.values())
    db.commit()
    return {"site": site, "block": block, "empty": empty, "flat": flat, "free": free, "chief": chief, "blocker": blocker,
            "tenant": tenant, "unplaced": unplaced, "occ": occ, "dues": dues, "debt": debt, "staff": staff,
            "ticket": ticket, "unit": unit, **rows}


def snapshot(db):
    db.expire_all()
    tables = [t for t in models.Base.metadata.sorted_tables if t.name not in ("login_attempts",)]
    return {t.name: sorted(map(repr, db.execute(select(t)).all())) for t in tables}


# (yol kalıbı, kaydın dünyadaki adı, form) — kapsamı form alanıyla belirlenenler SCOPED listesinde
FOREIGN = [
    ("GET", "/apartments/{apartment_id}", "flat", {}),
    ("GET", "/apartments/{apartment_id}/edit", "flat", {}),
    ("GET", "/apartments/{apartment_id}/statement", "flat", {}),
    ("POST", "/apartments/{apartment_id}/delete", "free", {}),
    ("POST", "/gas-subscriptions/{apartment_id}/set", "flat", {"value": "yes"}),
    ("POST", "/sites/{site_id}/delete", "site", {}),
    ("POST", "/blocks/{block_id}/delete", "empty", {}),
    ("POST", "/residents/{occupancy_id}/end", "occ", {}),
    ("GET", "/users/{user_id}/edit", "tenant", {}),
    ("GET", "/users/{user_id}/edit", "chief", {}),
    ("POST", "/users/{user_id}/edit", "tenant", {"full_name": "x", "role": "resident", "email": "x@test"}),
    ("POST", "/users/{user_id}/edit", "chief", {"full_name": "x", "role": "resident", "email": "x@test"}),
    ("POST", "/users/{user_id}/toggle", "tenant", {}),
    ("POST", "/users/{user_id}/toggle", "blocker", {}),
    ("POST", "/users/{user_id}/toggle", "chief", {}),
    ("POST", "/dues/{dues_id}/generate", "dues", {}),
    ("POST", "/dues/{dues_id}/undo", "dues", {}),
    ("GET", "/debts/{debt_id}", "debt", {}),
    ("POST", "/debts/{debt_id}/late-fee", "debt", {}),
    ("POST", "/debts/{debt_id}/pay", "debt", {"amount": "5", "paid_at": DAY}),
    ("POST", "/debts/{debt_id}/delete", "debt", {}),
    ("POST", "/payments/{payment_id}/delete", "payment", {}),
    ("POST", "/expenses/{expense_id}/delete", "expense", {}),
    ("GET", "/tickets/{ticket_id}", "ticket", {}),
    ("POST", "/tickets/{ticket_id}/status", "ticket", {"status": "closed"}),
    ("POST", "/tickets/{ticket_id}/comment", "ticket", {"body": "x"}),
    ("POST", "/tickets/{ticket_id}/workorder", "ticket", {}),
    ("GET", "/ticket-photos/{photo_id}", "photo", {}),
    ("POST", "/staff/{staff_id}/toggle", "staff", {}),
    ("POST", "/tasks/{work_order_id}/status", "work", {"status": "done"}),
    ("POST", "/tasks/{work_order_id}/delete", "work", {}),
    ("GET", "/documents/{document_id}/download", "document", {}),
    ("POST", "/documents/{document_id}/delete", "document", {}),
    ("POST", "/announcements/{announcement_id}/delete", "announcement", {}),
    ("POST", "/unit-types/{type_id}/delete", "unit", {}),
]
# Kaydı kişiye ait olan ya da herkese açık adresler
PERSONAL = {"/messages/{thread_id}", "/messages/{thread_id}/reply", "/notifications/{notification_id}/go",
            "/davet/{token}", "/reports/export/{kind}"}


def scoped_requests(w, own):
    """Yabancı siteyi form alanıyla hedefleyen istekler."""
    site, block, flat = w["site"].id, w["block"].id, w["flat"].id
    out = [
        ("/sites/save", {"site_id": site, "name": "x"}),
        ("/blocks/save", {"site_id": site, "name": "x"}),
        ("/blocks/save", {"block_id": block, "site_id": own["site"].id, "name": "x"}),
        ("/apartments/bulk", {"block_id": block, "count": 1, "start_number": 50}),
        ("/apartments/save", {"block_id": block, "floor_no": 1, "number": "77"}),
        ("/apartments/save", {"apartment_id": flat, "block_id": own["block_a"].id, "floor_no": 1, "number": "77"}),
        ("/residents/add", {"apartment_id": w["free"].id, "user_id": own["resident"].id, "occ_type": "owner", "start_date": DAY}),
        ("/residents/add", {"apartment_id": own["apartments"][0].id, "user_id": w["tenant"].id, "occ_type": "owner", "start_date": DAY}),
        ("/residents/add", {"apartment_id": own["apartments"][0].id, "user_id": w["unplaced"].id, "occ_type": "owner", "start_date": DAY}),
        ("/residents/quick", {"block_id": block, "start_date": DAY}),
        ("/invites", {"user_ids": [w["tenant"].id]}),
        ("/invites", {"user_ids": [w["chief"].id]}),
        ("/debts/new", {"apartment_id": flat, "description": "x", "amount": "5", "due_date": DAY}),
        ("/dues/surcharge/apply", {"site_id": site}),
        ("/staff/save", {"site_id": site, "full_name": "x", "title": "x"}),
        ("/staff/save", {"staff_id": w["staff"].id, "site_id": own["site"].id, "full_name": "x", "title": "x"}),
        ("/tasks/new", {"scope": f"site:{own['site'].id}", "title": "x", "staff_id": w["staff"].id}),
        ("/unit-types/save", {"site_id": site, "type_id": "", "name": "x", "amount": "5"}),
        ("/users/new", {"full_name": "x", "role": "building_manager", "block_id": block}),
        ("/users/new", {"full_name": "x", "role": "resident", "site_id": site}),
        ("/messages/new", {"recipient_id": w["tenant"].id, "subject": "x", "body": "x"}),
        ("/tickets/new", {"apartment_id": flat, "category": "fault", "title": "x", "description": "x"}),
    ]
    for scope in (f"site:{site}", f"block:{block}"):
        out += [
            ("/dues/new", {"scope": scope, "period": "2026-12", "amount": "5", "due_date": DAY}),
            ("/debts/bulk", {"scope": scope, "category": "other", "amount": "5", "due_date": DAY, "description": "x"}),
            ("/expenses/new", {"scope": scope, "category": "x", "amount": "5", "expense_date": DAY}),
            ("/announcements/new", {"scope": scope, "title": "x", "body": "x"}),
            ("/tasks/new", {"scope": scope, "title": "x"}),
        ]
    return out


# Apartman yöneticisinin formdaki kapsamı yok sayılır, kendi bloğu kullanılır
BLOCK_MANAGER_OWN_SCOPE = ("/dues/new", "/debts/bulk", "/expenses/new", "/announcements/new")


def routes():
    return [(m, r.path) for r in app.routes if hasattr(r, "methods") for m in r.methods if m in ("GET", "POST")]


def test_every_record_route_is_covered():
    """Kayıt numarası alan yeni bir adres eklenirse FOREIGN listesine de yazılmalı."""
    tested = {(m, p) for m, p, _, _ in FOREIGN}
    missing = [(m, p) for m, p in routes()
               if "{" in p and p not in PERSONAL and not p.startswith(("/docs", "/static")) and (m, p) not in tested]
    assert missing == []


@pytest.mark.parametrize("actor", ["admin", "manager"])
def test_foreign_site_is_closed(client, db_session, seed_data, world, actor):
    login(client, seed_data[actor])
    before = snapshot(db_session)
    open_doors = []
    for method, path, key, form in FOREIGN:
        url = path[: path.index("{")] + str(world[key].id) + path[path.index("}") + 1:]
        r = client.request(method, url, data=form or None, follow_redirects=False)
        if r.status_code != 403:
            open_doors.append((method, url, r.status_code))
    for url, form in scoped_requests(world, seed_data):
        if actor == "manager" and (url in BLOCK_MANAGER_OWN_SCOPE or (url == "/tasks/new" and "staff_id" not in form)):
            continue
        r = client.post(url, data=form, follow_redirects=False)
        if r.status_code != 403:
            open_doors.append(("POST", url, form, r.status_code))
    assert open_doors == []
    assert snapshot(db_session) == before


PAGES = ["/", "/sites", "/blocks", "/apartments", "/apartments/new", "/gas-subscriptions", "/unit-types", "/residents",
         "/residents/quick", "/invites", "/users", "/users/new", "/dues", "/debts", "/payments", "/expenses", "/tickets",
         "/tickets/new", "/staff", "/tasks", "/messages/new", "/documents", "/announcements", "/reports",
         "/reports/export/debts", "/reports/export/payments", "/reports/export/expenses"]


@pytest.mark.parametrize("actor", ["admin", "manager", "resident"])
def test_foreign_site_not_listed(client, seed_data, world, actor):
    login(client, seed_data[actor])
    own_flat = f"/apartments/{seed_data['apartments'][0].id}"
    edits = [f"/sites?edit={world['site'].id}", f"/blocks?edit={world['block'].id}", f"/staff?edit={world['staff'].id}",
             f"/invites?kisi={world['tenant'].id}"]
    leaks = [p for p in PAGES + [own_flat] + edits if "GIZLI" in client.get(p).text]
    assert leaks == []


def test_page_list_is_complete():
    skip = {"/login", "/logout", "/hesabim", "/parolami-unuttum", "/kvkk", "/gizlilik", "/setup", "/messages",
            "/notifications", "/notifications/unread-count", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    assert [p for m, p in routes() if m == "GET" and "{" not in p and p not in skip and p not in PAGES] == []


def test_own_site_manager_and_superadmin_reach_everything(client, db_session, seed_data, world):
    boss = person(db_session, "super", "site_manager", is_superadmin=True)
    db_session.commit()
    for actor in (world["chief"], boss):
        login(client, actor)
        for method, path, key, _ in FOREIGN:
            if method == "GET" and key not in ("document", "chief", "photo"):
                url = path[: path.index("{")] + str(world[key].id) + path[path.index("}") + 1:]
                assert client.get(url).status_code == 200, (actor.email, url)
        for page in PAGES:
            assert client.get(page).status_code == 200, (actor.email, page)
    assert "GIZLI-borc" in client.get("/debts").text and "GIZLI-sakin" in client.get("/users").text


# ---------- Yetki yükseltme ----------

def edit(client, target, **form):
    data = {"full_name": target.full_name, "email": target.email, "role": target.role} | form
    return client.post(f"/users/{target.id}/edit", data=data, follow_redirects=False)


@pytest.fixture()
def owner(db_session, seed_data):
    u = person(db_session, "sahip", "site_manager", is_superadmin=True, is_owner=True)
    db_session.commit()
    return u


def test_site_manager_cannot_escalate(client, db_session, seed_data, world, owner):
    admin, resident = seed_data["admin"], seed_data["resident"]
    login(client, admin)
    assert edit(client, resident, role="site_manager").status_code == 403
    assert edit(client, resident, role="building_manager", block_id=world["block"].id).status_code == 403
    assert client.post("/users/new", data={"full_name": "x", "role": "site_manager"}).status_code == 403
    edit(client, admin, superadmin="1", site_ids=[world["site"].id])  # kendi hesabı: yetki alanları yok sayılır
    db_session.expire_all()
    assert not admin.is_superadmin and [s.id for s in admin.managed_sites] == [seed_data["site"].id]
    for path in (f"/users/{owner.id}/edit", f"/invites?kisi={owner.id}", "/users"):
        assert owner.email not in client.get(path).text
    assert client.post(f"/users/{owner.id}/toggle").status_code == 403
    assert client.post("/invites", data={"user_ids": [owner.id]}).status_code == 403


def test_only_superadmin_sets_passwords(client, db_session, seed_data, owner):
    admin, resident = seed_data["admin"], seed_data["resident"]
    old = resident.password_hash
    login(client, admin)
    assert 'name="password"' not in client.get(f"/users/{resident.id}/edit").text
    assert 'name="password"' not in client.get("/users/new").text
    for target in (resident, admin):
        assert edit(client, target, password="yeniparola1").status_code == 403
    r = client.post("/users/new", data={"full_name": "x", "email": "x@test", "role": "resident", "password": "yeniparola1"})
    assert r.status_code == 403
    db_session.expire_all()
    assert resident.password_hash == old
    assert "Parola yenileme" in client.post("/invites", data={"user_ids": [resident.id]}).text  # bağlantı serbest
    login(client, owner)
    assert edit(client, resident, password="yeniparola1").status_code == 303
    login(client, resident, "yeniparola1")


def test_only_owner_grants_superadmin(client, db_session, seed_data, world, owner):
    admin = seed_data["admin"]
    login(client, owner)
    assert edit(client, admin, superadmin="1", site_ids=[seed_data["site"].id]).status_code == 303
    db_session.expire_all()
    assert admin.is_superadmin and not admin.is_owner and admin.role_label == "Süper Yönetici"

    login(client, admin)  # verilmiş süper yönetici: bütün siteler açık, ama yetki dağıtamaz
    assert client.get(f"/apartments/{world['flat'].id}").status_code == 200
    assert 'name="superadmin"' not in client.get(f"/users/{world['chief'].id}/edit").text
    assert edit(client, world["chief"], superadmin="1").status_code == 403
    assert edit(client, owner, password="yeniparola1").status_code == 403
    assert owner.email not in client.get("/users").text
    assert edit(client, world["chief"], site_ids=[seed_data["site"].id, world["site"].id]).status_code == 303
    db_session.expire_all()
    assert len(world["chief"].managed_sites) == 2

    login(client, owner)  # geri alınca atandığı siteye döner
    assert edit(client, admin, site_ids=[seed_data["site"].id]).status_code == 303
    login(client, admin)
    assert client.get(f"/apartments/{world['flat'].id}").status_code == 403


def test_person_in_two_sites_is_managed_by_neither(client, db_session, seed_data, world):
    both = person(db_session, "ikisite")
    db_session.add_all([
        models.Occupancy(apartment_id=world["free"].id, user_id=both.id, type="owner", start_date=date(2026, 1, 1)),
        models.Occupancy(apartment_id=seed_data["apartments"][1].id, user_id=both.id, type="owner", start_date=date(2026, 1, 1)),
    ])
    db_session.commit()
    login(client, seed_data["admin"])
    assert "GIZLI-ikisite" in client.get("/users").text
    assert client.post("/invites", data={"user_ids": [both.id]}).status_code == 403
    assert client.post(f"/users/{both.id}/toggle").status_code == 403


def test_manager_living_elsewhere_is_only_a_resident_there(client, db_session, seed_data, world):
    admin = seed_data["admin"]
    db_session.add(models.Occupancy(apartment_id=world["free"].id, user_id=admin.id, type="owner", start_date=date(2026, 1, 1)))
    debt = models.Debt(apartment_id=world["free"].id, description="kendi borcu", amount=Decimal("100"),
                       due_date=date.today() - timedelta(days=100))
    db_session.add(debt)
    db_session.commit()
    login(client, admin)
    page = client.get(f"/debts/{debt.id}")
    assert page.status_code == 200 and f"/debts/{debt.id}/pay" not in page.text
    assert client.post(f"/debts/{debt.id}/pay", data={"amount": "100", "paid_at": DAY}).status_code == 403
    assert client.post(f"/debts/{debt.id}/delete").status_code == 403
    client.post("/debts/late-fees/apply")
    assert db_session.scalars(select(models.Debt).where(models.Debt.source_debt_id == debt.id)).all() == []


# ---------- Atama, bildirim, kurulum ----------

def test_new_site_belongs_to_its_creator(client, db_session, seed_data, world):
    login(client, seed_data["admin"])
    client.post("/sites/save", data={"name": "Yeni Demo"})
    site = db_session.scalar(select(models.Site).where(models.Site.name == "Yeni Demo"))
    assert [m.id for m in site.managers] == [seed_data["admin"].id]
    # Başka yöneticinin sitesiyle aynı ad: varlığı sızdırılmaz
    setup = {"site": {"name": "GIZLI-site"}, "types": [{"name": "2+1", "amount": ""}],
             "blocks": [{"name": "A", "flats": [{"floor": 1, "number": "1", "type": "2+1"}]}]}
    assert client.post("/setup", json=setup).status_code == 200
    assert client.post("/setup", json=setup).status_code == 422
    assert client.post(f"/sites/{site.id}/delete", follow_redirects=False).headers["location"].startswith("/sites?msg=")


def test_notifications_go_to_assigned_managers(client, db_session, seed_data, world, owner):
    def ticket(user, flat):
        login(client, user)
        client.post("/tickets/new", data={"apartment_id": flat.id, "category": "fault", "title": "x", "description": "x"})
        ids = set(db_session.scalars(select(models.Notification.user_id)))
        db_session.query(models.Notification).delete()
        db_session.commit()
        return ids

    assert ticket(world["tenant"], world["flat"]) == {world["chief"].id, world["blocker"].id}
    login(client, world["tenant"])
    assert owner.full_name not in client.get("/messages/new").text
    world["chief"].is_active = False
    db_session.commit()
    assert owner.id in ticket(world["tenant"], world["flat"])  # yöneticisiz site süper yöneticiye düşer

    client.cookies.clear()
    client.post("/parolami-unuttum", data={"email": seed_data["resident"].email})
    assert set(db_session.scalars(select(models.Notification.user_id))) == {seed_data["admin"].id}


def test_new_resident_visible_to_creator(client, db_session, seed_data, world):
    login(client, seed_data["admin"])
    client.post("/users/new", data={"full_name": "Yeni Demo Kişi", "role": "resident"})
    assert "Yeni Demo Kişi" in client.get("/users").text
    assert "Yeni Demo Kişi" in client.get("/residents").text
    login(client, world["chief"])
    assert "Yeni Demo Kişi" not in client.get("/users").text


def test_quick_entry_does_not_match_foreign_people(client, db_session, seed_data, world):
    login(client, seed_data["admin"])
    flat = seed_data["apartments"][1]
    r = client.post("/residents/quick", data={
        "block_id": flat.block_id, "start_date": DAY, f"name-owner-{flat.id}": world["tenant"].full_name}, follow_redirects=False)
    assert r.status_code == 303
    db_session.expire_all()
    assert flat.owner.user_id != world["tenant"].id


def test_schema_has_assignment_table(db_session):
    assert "site_managers" in inspect(db_session.get_bind()).get_table_names()
