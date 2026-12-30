"""Pencere olarak açılan ekranlar: talep detayı, kullanıcı ekleme ve düzenleme, mesajlaşma."""
import pytest
from sqlalchemy import select

from app import models

WINDOW = {"X-Pencere": "1"}


def login(client, email):
    client.cookies.clear()
    client.post("/login", data={"email": email, "password": "test1234"})


@pytest.fixture()
def ticket(db_session, seed_data):
    t = models.Ticket(apartment_id=seed_data["apartments"][0].id, created_by=seed_data["resident"].id, title="Musluk", description="d")
    db_session.add(t)
    db_session.commit()
    return t


def test_ticket_detail_is_a_fragment(client, seed_data, ticket):
    login(client, "resident@test")
    r = client.get(f"/tickets/{ticket.id}", headers=WINDOW)
    assert r.headers["x-pencere"] == "1" and "Musluk" in r.text and "<html" not in r.text
    assert "Durum Değiştir" not in r.text  # yönetici işlemleri sakine çıkmaz
    login(client, "admin@test")
    assert "Durum Değiştir" in client.get(f"/tickets/{ticket.id}", headers=WINDOW).text


def test_direct_address_opens_on_list(client, seed_data, ticket):
    login(client, "resident@test")
    r = client.get(f"/tickets/{ticket.id}?msg=Talep oluşturuldu", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/tickets?msg=Talep%20olu%C5%9Fturuldu#talep-{ticket.id}"
    page = client.get("/tickets").text
    assert f'href="/tickets/{ticket.id}" data-pencere' in page and 'id="pencere"' in page


def test_actions_return_to_window(client, db_session, seed_data, ticket):
    login(client, "admin@test")
    r = client.post(f"/tickets/{ticket.id}/comment", data={"body": "bakıyoruz"}, headers=WINDOW)
    assert r.headers["x-pencere"] == "1" and "bakıyoruz" in r.text and "Yorum eklendi" in r.text
    r = client.post(f"/tickets/{ticket.id}/status", data={"status": "resolved"}, headers=WINDOW)
    assert "Durum güncellendi" in r.text
    db_session.expire_all()
    assert ticket.status == "resolved"


def test_new_user_window(client, db_session, seed_data):
    login(client, "admin@test")
    assert 'href="/users/new" data-pencere="yeni"' in client.get("/users").text
    r = client.get("/users/new", headers=WINDOW)
    assert 'action="/users/new"' in r.text and "<html" not in r.text
    assert client.get("/users/new", follow_redirects=False).headers["location"] == "/users#yeni"
    # Hata, pencerenin okuduğu err parametresiyle döner; kayıt açılmaz
    r = client.post("/users/new", data={"full_name": "x", "role": "resident", "email": "resident@test"}, headers=WINDOW)
    assert r.url.params["err"] == "Bu e-posta zaten kayıtlı"
    r = client.post("/users/new", data={"full_name": "Yeni Demo", "role": "resident"}, headers=WINDOW)
    assert r.url.path == "/users" and "x-pencere" not in r.headers
    person = db_session.scalar(select(models.User).where(models.User.full_name == "Yeni Demo"))
    assert person is not None


def test_edit_user_window(client, db_session, seed_data):
    login(client, "admin@test")
    person = seed_data["resident"]
    url = f"/users/{person.id}/edit"
    assert f'href="{url}" data-pencere' in client.get("/users").text
    page = client.get(url, headers=WINDOW).text
    assert "Kullanıcı Düzenle" in page and f'action="{url}"' in page and f'value="{person.full_name}"' in page and "<html" not in page
    assert client.get(url, follow_redirects=False).headers["location"] == f"/users#kullanici-{person.id}"
    r = client.post(url, data={"full_name": "x", "role": "resident", "email": "admin@test"}, headers=WINDOW)
    assert r.url.params["err"] == "Bu e-posta zaten kayıtlı"
    r = client.post(url, data={"full_name": "Demo Değişti", "role": "resident", "email": "resident@test"}, headers=WINDOW)
    assert r.url.path == "/users" and "Demo Değişti" in r.text


def test_new_message_window(client, db_session, seed_data):
    login(client, "resident@test")
    assert 'href="/messages/new" data-pencere="yeni"' in client.get("/messages").text
    page = client.get("/messages/new", headers=WINDOW).text
    admin = seed_data["admin"]
    assert 'action="/messages/new"' in page and f'<option value="{admin.id}">' in page and "<html" not in page
    assert client.get("/messages/new", follow_redirects=False).headers["location"] == "/messages#yeni"
    r = client.post("/messages/new", data={"recipient_id": admin.id, "subject": "Demo konu", "body": "merhaba"}, headers=WINDOW)
    thread = db_session.scalar(select(models.MessageThread))
    url = f"/messages/{thread.id}"
    assert r.url.path == url and r.headers["x-pencere"] == "1" and "merhaba" in r.text and "<html" not in r.text

    login(client, "admin@test")
    assert f'href="{url}" data-pencere' in client.get("/messages").text
    assert client.get(url, follow_redirects=False).headers["location"] == f"/messages#mesaj-{thread.id}"
    db_session.expire_all()
    thread.messages[0].read_at = None
    db_session.commit()
    assert "data-yenile" in client.get(url, headers=WINDOW).text  # okununca arkadaki liste yenilenir
    assert "data-yenile" not in client.get(url, headers=WINDOW).text
    r = client.post(f"{url}/reply", data={"body": "buyurun"}, headers=WINDOW, follow_redirects=False)
    assert r.headers["location"] == url
    db_session.expire_all()  # testte bütün istekler aynı oturumu kullanır
    r = client.get(url, headers=WINDOW)
    assert "buyurun" in r.text and f'action="{url}/reply"' in r.text
    login(client, "manager@test")
    assert client.get(url, headers=WINDOW).status_code == 403


def test_expired_session_goes_to_login(client, seed_data, ticket):
    client.cookies.clear()
    r = client.get(f"/tickets/{ticket.id}", headers=WINDOW)
    assert r.url.path == "/login" and "x-pencere" not in r.headers
