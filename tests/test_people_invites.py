"""Hızlı sakin girişi, davet bağlantısı ve telefonla giriş."""
import re
from datetime import date, datetime, timedelta

import pytest

from app import models
from app.auth import create_invite
from app.services.people import fold_name, natural_key, normalize_phone, whatsapp_number


def login(client, email, password="test1234"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


def quick(client, block, **fields):
    data = {"block_id": block.id, "start_date": "2026-12-29"}
    data.update({k.replace("_", "-"): v for k, v in fields.items()})
    return client.post("/residents/quick", data=data, follow_redirects=False)


def by_name(db, name):
    return db.query(models.User).filter_by(full_name=name).all()


@pytest.mark.parametrize("raw, expected", [
    ("0532 123 45 67", "05321234567"), ("5321234567", "05321234567"), ("+90 (532) 123-45-67", "05321234567"),
    ("00905321234567", "05321234567"), ("905321234567", "05321234567"), ("0212 555 44 33", "02125554433"),
    ("+49 151 23456789", "+4915123456789"), ("", None), (None, None), ("12345", None),
    ("0532 123 45 67 / 0533", None), ("5,32123E+09", None), ("yok", None),
])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


def test_name_and_number_helpers():
    assert fold_name("  İSMAİL  IŞIK ") == fold_name("ismail ışık")
    assert sorted(["10", "2", "1", "10A"], key=natural_key) == ["1", "2", "10", "10A"]
    assert whatsapp_number("05321234567") == "905321234567"
    assert whatsapp_number("02125554433") is None


def test_quick_entry_creates_people(client, db_session, seed_data):
    a1, a2 = seed_data["apartments"][:2]
    login(client, "manager@test")
    page = client.get("/residents/quick")
    assert page.status_code == 200
    assert f'name="name-owner-{a1.id}"' in page.text
    assert f'name="name-tenant-{a1.id}"' not in page.text  # kiracısı var: ad kilitli

    r = quick(client, seed_data["block_a"], **{
        f"name_owner_{a1.id}": "Ayşe  Yılmaz", f"phone_owner_{a1.id}": "532 111 22 33",
        f"name_owner_{a2.id}": "Mehmet Can",
    })
    assert r.status_code == 303 and r.headers["location"].startswith("/invites")
    [ayse] = by_name(db_session, "Ayşe Yılmaz")
    assert (ayse.phone, ayse.email, ayse.password_hash, ayse.role) == ("05321112233", None, None, "resident")
    db_session.expire_all()
    assert a1.owner.user_id == ayse.id and a1.owner.start_date == date(2026, 12, 29)
    assert a2.owner.user.full_name == "Mehmet Can"
    assert "Ayşe Yılmaz" in client.get("/invites").text


def test_quick_entry_is_all_or_nothing(client, db_session, seed_data):
    a1, a2 = seed_data["apartments"][:2]
    login(client, "manager@test")
    r = quick(client, seed_data["block_a"], **{
        f"name_owner_{a1.id}": "Ayşe Yılmaz",
        f"name_owner_{a2.id}": "Mehmet Can", f"phone_owner_{a2.id}": "123",
    })
    assert r.status_code == 422
    assert "Telefon anlaşılamadı" in r.text and 'value="Ayşe Yılmaz"' in r.text
    r2 = quick(client, seed_data["block_a"], **{f"phone_owner_{a1.id}": "05321112233"})
    assert r2.status_code == 422 and "Ad soyad eksik" in r2.text
    assert by_name(db_session, "Ayşe Yılmaz") == []


def test_same_name_asks_before_merging(client, db_session, seed_data):
    a1, a2 = seed_data["apartments"][:2]
    login(client, "manager@test")
    names = {f"name_owner_{a1.id}": "Ali Vural", f"name_owner_{a2.id}": "ALİ VURAL"}
    r = quick(client, seed_data["block_a"], **names)
    assert r.status_code == 422 and "Aynı kişi (A No 1)" in r.text
    assert by_name(db_session, "Ali Vural") == []

    r = quick(client, seed_data["block_a"], **names, **{f"choice_owner_{a2.id}": f"owner-{a1.id}"})
    assert r.status_code == 303
    db_session.expire_all()
    assert a1.owner.user_id == a2.owner.user_id


def test_same_name_different_person(client, db_session, seed_data):
    a1, a2 = seed_data["apartments"][:2]
    login(client, "manager@test")
    names = {f"name_owner_{a1.id}": "Ali Vural", f"name_owner_{a2.id}": "Ali Vural"}
    assert quick(client, seed_data["block_a"], **names, **{f"choice_owner_{a2.id}": "new"}).status_code == 303
    db_session.expire_all()
    assert a1.owner.user_id != a2.owner.user_id


def test_phone_decides_identity_without_asking(client, db_session, seed_data):
    a1, a2 = seed_data["apartments"][:2]
    login(client, "manager@test")
    base = {f"name_owner_{a1.id}": "Ali Vural", f"phone_owner_{a1.id}": "05321112233",
            f"name_owner_{a2.id}": "Ali Vural"}
    assert quick(client, seed_data["block_a"], **base, **{f"phone_owner_{a2.id}": "5321112233"}).status_code == 303
    db_session.expire_all()
    assert a1.owner.user_id == a2.owner.user_id
    # Aynı isim, farklı telefon: ayrı kişi (B blokta, site yöneticisi)
    login(client, "admin@test")
    b2 = seed_data["apartments"][3]
    assert quick(client, seed_data["block_b"], **{
        f"name_owner_{b2.id}": "Ali Vural", f"phone_owner_{b2.id}": "05339998877"}).status_code == 303
    assert len(by_name(db_session, "Ali Vural")) == 2


def test_quick_entry_phone_edit_limits(client, db_session, seed_data):
    a1 = seed_data["apartments"][0]
    resident = seed_data["resident"]  # parolası var
    login(client, "manager@test")
    quick(client, seed_data["block_a"], **{f"phone_tenant_{a1.id}": "05321112233"})
    db_session.refresh(resident)
    assert resident.phone is None  # açılmış hesabın telefonunu bina yöneticisi değiştiremez
    login(client, "admin@test")
    quick(client, seed_data["block_a"], **{f"phone_tenant_{a1.id}": "05321112233"})
    db_session.refresh(resident)
    assert resident.phone == "05321112233"


def test_quick_entry_scope(client, seed_data):
    login(client, "manager@test")
    assert client.get(f"/residents/quick?block_id={seed_data['block_b'].id}").status_code == 403
    assert quick(client, seed_data["block_b"]).status_code == 403
    login(client, "resident@test")
    assert client.get("/residents/quick").status_code == 403


def test_quick_entry_large_block(client, db_session, seed_data):
    block = seed_data["block_a"]
    flats = [models.Apartment(block_id=block.id, floor_no=1, number=str(n)) for n in range(100, 400)]
    db_session.add_all(flats)
    db_session.commit()
    db_session.expire_all()
    login(client, "manager@test")
    fields = {}
    for i, a in enumerate(flats):
        fields |= {f"name_owner_{a.id}": f"Kişi {i}", f"phone_owner_{a.id}": f"0532{i:07d}",
                   f"name_tenant_{a.id}": "", f"phone_tenant_{a.id}": ""}
    assert quick(client, block, **fields).status_code == 303
    assert db_session.query(models.User).filter(models.User.full_name.like("Kişi %")).count() == 300


def make_person(db, phone="05321112233", **kw):
    person = models.User(full_name="Davetli Kişi", phone=phone, role=models.ROLE_RESIDENT, **kw)
    db.add(person)
    db.flush()
    return person


def invite(db, person):
    token = create_invite(person)
    db.commit()
    return f"/davet/{token}"


PASSWORDS = {"password": "yeniparola1", "password2": "yeniparola1"}


def test_invite_flow_and_phone_login(client, db_session, seed_data):
    person = make_person(db_session)
    db_session.add(models.Occupancy(apartment_id=seed_data["apartments"][1].id, user_id=person.id,
                                    type="owner", start_date=date(2026, 1, 1)))
    db_session.commit()
    login(client, "manager@test")
    page = client.post("/invites", data={"user_ids": [person.id]})
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert "https://wa.me/905321112233?text=" in page.text
    path = re.search(r"/davet/[\w-]+", page.text).group()
    db_session.refresh(person)
    assert path.split("/")[-1] not in (person.invite_token_hash or "")

    client.cookies.clear()
    assert client.get(path).status_code == 200
    assert client.get(path).status_code == 200  # önizleme botu açsa da bağlantı tükenmez
    r = client.post(path, data=PASSWORDS, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert "Davetli Kişi" in client.get("/").text

    assert client.get(path).status_code == 410  # tek kullanımlık
    assert client.post(path, data=PASSWORDS).status_code == 410
    client.cookies.clear()
    assert login(client, "0532 111 22 33", "yeniparola1").status_code == 303
    assert login(client, "0532 111 22 33", "yanlis").status_code == 401


def test_invite_expiry_renewal_and_deactivation(client, db_session, seed_data):
    person = make_person(db_session)
    old = invite(db_session, person)
    new = invite(db_session, person)
    assert client.get(old).status_code == 410 and client.get(new).status_code == 200
    person.invite_expires_at = datetime.now() - timedelta(seconds=1)
    db_session.commit()
    assert client.get(new).status_code == 410 and person.account_status == "expired"
    path = invite(db_session, person)
    person.is_active = False
    db_session.commit()
    assert client.post(path, data=PASSWORDS).status_code == 410


@pytest.mark.parametrize("data, message", [
    ({"password": "kisa", "password2": "kisa"}, "en az 8"),
    ({"password": "yeniparola1", "password2": "baskaparola"}, "birbirini tutmuyor"),
    ({"password": "ş" * 40, "password2": "ş" * 40}, "çok uzun"),
    ({**PASSWORDS, "email": "RESIDENT@test"}, "başka bir hesapta"),
])
def test_invite_validation(client, db_session, seed_data, data, message):
    person = make_person(db_session)
    path = invite(db_session, person)
    r = client.post(path, data=data)
    assert r.status_code == 400 and message in r.text
    db_session.refresh(person)
    assert person.password_hash is None and client.get(path).status_code == 200


def test_invite_requires_a_login_identity(client, db_session, seed_data):
    nophone = invite(db_session, make_person(db_session, phone=None))
    assert client.post(nophone, data=PASSWORDS).status_code == 400
    # Telefonu paylaşan ikinci hesap e-posta vermeli (ör. eşler)
    first, second = make_person(db_session), make_person(db_session)
    assert client.post(invite(db_session, first), data=PASSWORDS, follow_redirects=False).status_code == 303
    path = invite(db_session, second)
    assert client.post(path, data=PASSWORDS).status_code == 400
    r = client.post(path, data={**PASSWORDS, "email": "es@test"}, follow_redirects=False)
    assert r.status_code == 303
    # İki hesapta parola da aynıysa telefonla giriş belirsizdir, reddedilir; e-posta çalışır
    assert login(client, "05321112233", "yeniparola1").status_code == 401
    assert login(client, "es@test", "yeniparola1").status_code == 303


def test_invite_permissions(client, db_session, seed_data):
    login(client, "manager@test")
    # Hesabı açık sakin, başka bloktaki kişi ve yönetici: apartman yöneticisi bağlantı üretemez
    for target in ("resident", "other", "admin"):
        assert client.post("/invites", data={"user_ids": [seed_data[target].id]}).status_code == 403
    login(client, "resident@test")
    assert client.get("/invites").status_code == 403
    login(client, "admin@test")
    page = client.post("/invites", data={"user_ids": [seed_data["resident"].id]})
    assert page.status_code == 200 and "Parola yenileme" in page.text
    assert login(client, "resident@test").status_code == 303  # yenisi belirlenene dek eski parola geçerli


def test_person_without_password_cannot_login(client, db_session, seed_data):
    make_person(db_session, email="bos@test")
    db_session.commit()
    for identifier in ("bos@test", "05321112233"):
        assert login(client, identifier, "").status_code in (401, 422)
        assert login(client, identifier, "None").status_code == 401


def test_users_form_optional_contact(client, db_session, seed_data):
    login(client, "admin@test")
    for name in ("Yalnız Ad Bir", "Yalnız Ad İki"):  # birden çok kişi e-postasız olabilir
        client.post("/users/new", data={"full_name": name, "role": "resident"})
        assert by_name(db_session, name)[0].email is None
    seed_data["admin"].is_superadmin = True  # parolayı yalnız süper yönetici yazabilir
    db_session.commit()
    r = client.post("/users/new", data={"full_name": "X", "role": "resident", "password": "test12345"},
                    follow_redirects=False)
    assert "err=" in r.headers["location"]
    rid = seed_data["resident"].id
    r = client.post(f"/users/{rid}/edit", data={"full_name": "Sakin", "role": "resident"}, follow_redirects=False)
    assert "err=" in r.headers["location"]  # hesabı olanın giriş bilgisi silinemez
    assert client.get("/users").status_code == 200
