"""Oturum güvenliği, giriş denemesi sınırı, parola değiştirme/unutma ve KVKK sayfaları."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import config, models
from app.auth import create_invite
from app.main import app
from app.services import login_guard

NEW = "yeniparola1"


def login(client, email="resident@test", password="test1234"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


def signed_in(client):
    return client.get("/", follow_redirects=False).status_code == 200


@pytest.fixture()
def other_device(client):
    return TestClient(app)  # aynı veritabanı, ayrı çerezler


def change_password(client, current="test1234", new=NEW, again=None):
    return client.post("/hesabim/parola", data={"current": current, "password": new, "password2": again or new},
                       follow_redirects=False)


# ---------- Çerez ----------

def test_cookie_secure_only_on_https(client, seed_data):
    assert "secure" not in login(client).headers["set-cookie"].lower()
    https = TestClient(app, base_url="https://testserver")
    cookie = login(https).headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie
    assert signed_in(https)


# ---------- Oturumların düşmesi ----------

def test_password_change_signs_out_other_devices(client, other_device, seed_data):
    login(client)
    login(other_device)
    assert "err=" not in change_password(client).headers["location"]
    assert signed_in(client) and not signed_in(other_device)
    client.cookies.clear()
    assert login(client).status_code == 401
    assert login(client, password=NEW).status_code == 303


def make_super(db, user):
    user.is_superadmin = user.is_owner = True
    db.commit()


def test_admin_reset_and_reset_link_sign_out(client, other_device, db_session, seed_data):
    resident = seed_data["resident"]
    make_super(db_session, seed_data["admin"])
    login(other_device)
    login(client, "admin@test")
    client.post(f"/users/{resident.id}/edit", data={
        "email": "resident@test", "full_name": "Sakin", "role": "resident", "password": NEW})
    assert not signed_in(other_device)
    login(other_device, password=NEW)
    assert signed_in(other_device)
    token = create_invite(resident)
    db_session.commit()
    TestClient(app).post(f"/davet/{token}", data={"email": "resident@test", "password": "baskaparola1", "password2": "baskaparola1"})
    assert not signed_in(other_device)


def test_admin_changing_own_password_stays_signed_in(client, db_session, seed_data):
    make_super(db_session, seed_data["admin"])
    login(client, "admin@test")
    client.post(f"/users/{seed_data['admin'].id}/edit", data={
        "email": "admin@test", "full_name": "Admin", "role": "site_manager", "password": NEW}, follow_redirects=False)
    assert signed_in(client)


def test_user_edit_without_password_keeps_session(client, other_device, seed_data):
    login(other_device)
    login(client, "admin@test")
    client.post(f"/users/{seed_data['resident'].id}/edit", data={
        "email": "resident@test", "full_name": "Sakin", "role": "resident"})
    assert signed_in(other_device)


def test_closed_account_session_does_not_revive(client, other_device, seed_data):
    login(other_device)
    login(client, "admin@test")
    client.post(f"/users/{seed_data['resident'].id}/toggle")
    assert not signed_in(other_device)
    client.post(f"/users/{seed_data['resident'].id}/toggle")
    assert not signed_in(other_device)
    login(other_device)
    assert signed_in(other_device)


# ---------- Parola değiştirme ----------

@pytest.mark.parametrize("kw", [
    {"current": "yanlis"}, {"new": "kisa"}, {"again": "baskaparola"}, {"new": "test1234"},
])
def test_password_change_rejected(client, seed_data, kw):
    login(client)
    assert "err=" in change_password(client, **kw).headers["location"]
    client.cookies.clear()
    assert login(client).status_code == 303


def test_password_change_cancels_old_reset_link(client, db_session, seed_data):
    token = create_invite(seed_data["resident"])
    db_session.commit()
    login(client)
    change_password(client)
    assert client.get(f"/davet/{token}").status_code == 410


def test_account_page(client, seed_data):
    assert client.get("/hesabim", follow_redirects=False).status_code == 303
    login(client)
    page = client.get("/hesabim")
    assert page.status_code == 200 and "resident@test" in page.text


def test_password_change_attempts_limited(client, seed_data):
    login(client)
    for _ in range(login_guard.PAIR_LIMIT):
        change_password(client, current="yanlis")
    assert "fazla" in change_password(client).headers["location"]


# ---------- Giriş denemesi sınırı ----------

def test_login_blocked_after_failures_then_opens(client, db_session, seed_data):
    for _ in range(login_guard.PAIR_LIMIT):
        assert login(client, password="yanlis").status_code == 401
    blocked = login(client, " RESIDENT@test ")
    assert blocked.status_code == 429 and "Çok fazla" in blocked.text
    assert login(client, "other@test").status_code == 303  # başkası etkilenmez
    db_session.execute(update(models.LoginAttempt).values(
        created_at=datetime.now() - login_guard.WINDOW - timedelta(seconds=1)))
    db_session.commit()
    assert login(client).status_code == 303


def test_success_resets_counter(client, seed_data):
    for _ in range(2):
        for _ in range(login_guard.PAIR_LIMIT - 1):
            login(client, password="yanlis")
        assert login(client).status_code == 303


def test_phone_spellings_share_counter(client, db_session, seed_data):
    seed_data["resident"].phone = "05321112233"
    db_session.commit()
    for i in range(login_guard.PAIR_LIMIT):
        login(client, ["0532 111 22 33", "+905321112233"][i % 2], "yanlis")
    assert login(client, "5321112233").status_code == 429


def test_ip_limit_and_no_personal_data(client, db_session, seed_data):
    for i in range(login_guard.IP_LIMIT):
        login(client, f"yok{i}@test", "yanlis")
    assert login(client).status_code == 429
    row = db_session.scalar(select(models.LoginAttempt).limit(1))
    assert "@" not in row.account and "testclient" not in row.ip


def test_old_attempts_are_deleted(client, db_session, seed_data):
    login(client, password="yanlis")
    db_session.execute(update(models.LoginAttempt).values(created_at=datetime.now() - timedelta(days=2)))
    db_session.commit()
    login(client)
    assert db_session.scalar(select(func.count()).select_from(models.LoginAttempt)) == 0


# ---------- Parolamı unuttum ----------

def forgot(client, email):
    return client.post("/parolami-unuttum", data={"email": email})


def test_forgot_notifies_site_manager_once(client, db_session, seed_data):
    assert "/parolami-unuttum" in client.get("/login").text
    known, unknown = forgot(client, "resident@test"), forgot(client, "yok@test")
    forgot(client, "resident@test")
    assert known.status_code == unknown.status_code == 200 and known.text == unknown.text
    notes = db_session.scalars(select(models.Notification)).all()
    assert [n.user_id for n in notes] == [seed_data["admin"].id]

    login(client, "admin@test")
    page = client.get(notes[0].link)
    assert page.status_code == 200 and "Sakin" in page.text and "parolasını yenilemek" in page.text
    links = client.post("/invites", data={"user_ids": [seed_data["resident"].id]})
    assert "Parola yenileme" in links.text


def test_forgot_ignores_closed_account_and_self(client, db_session, seed_data):
    seed_data["other"].is_active = False
    db_session.commit()
    forgot(client, "other@test")
    forgot(client, "admin@test")  # tek site yöneticisi: haber verilecek başka kimse yok
    assert db_session.scalar(select(func.count()).select_from(models.Notification)) == 0


def test_reset_card_respects_permissions(client, seed_data):
    login(client, "manager@test")
    assert "parolasını yenilemek" not in client.get(f"/invites?kisi={seed_data['resident'].id}").text


# ---------- KVKK ve gizlilik ----------

@pytest.mark.parametrize("path", ["/kvkk", "/gizlilik"])
def test_legal_pages_public(client, seed_data, monkeypatch, path):
    monkeypatch.setattr(config, "DATA_CONTROLLER", dict.fromkeys(config.DATA_CONTROLLER, ""))
    page = client.get(path)
    assert page.status_code == 200 and "Taslak" in page.text
    monkeypatch.setattr(config, "DATA_CONTROLLER", dict.fromkeys(config.DATA_CONTROLLER, "Demo <Yönetimi>"))
    page = client.get(path)
    assert "Taslak" not in page.text and "Demo &lt;Yönetimi&gt;" in page.text
    login(client)
    assert client.get(path).status_code == 200


def test_legal_links(client, db_session, seed_data):
    token = create_invite(seed_data["resident"])
    db_session.commit()
    for path in ("/login", f"/davet/{token}"):
        text = client.get(path).text
        assert 'href="/kvkk"' in text and 'href="/gizlilik"' in text
