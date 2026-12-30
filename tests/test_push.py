"""Telefona anlık bildirim: kayıt, sahiplik, kilit ekranı metni ve gönderim."""
import json

import http_ece
import pytest
import pywebpush
import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app import config, models
from app.services import notify, push

PHONE = ec.generate_private_key(ec.SECP256R1())
P256DH = push._b64(PHONE.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))
AUTH = push._b64(b"0123456789abcdef")
FCM = "https://fcm.googleapis.com/fcm/send/"


class Now:
    """Arka plan kuyruğu yerine hemen çalıştırır."""

    def submit(self, fn, *args):
        fn(*args)


@pytest.fixture
def sent(monkeypatch):
    """Bildirim servisine giden istekler; telefonun yaptığı gibi çözülmüş halde."""
    key = push._b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))
    monkeypatch.setattr(config, "PUSH_KEY", key)
    monkeypatch.setattr(push, "_pool", Now())
    calls = []

    def post(url, data=None, headers=None, **kw):
        body = http_ece.decrypt(data, private_key=PHONE, auth_secret=push._raw(AUTH), version="aes128gcm")
        calls.append((url, json.loads(body), headers))
        reply = requests.Response()
        reply.status_code, reply._content = 410 if url.endswith("silinmis") else 201, b""
        return reply

    monkeypatch.setattr(pywebpush.requests, "post", post)
    return calls


def login(client, email):
    assert "err" not in str(client.post("/login", data={"email": email, "password": "test1234"}).url)


def register(client, name="a", kinds=("debts", "messages"), **over):
    body = {"endpoint": FCM + name, "p256dh": P256DH, "auth": AUTH, "kinds": list(kinds)} | over
    return client.post("/push", json=body, follow_redirects=False).status_code


def devices(db):
    db.expire_all()
    return {d.endpoint.removeprefix(FCM): d.user_id for d in db.query(models.PushDevice)}


def test_lock_screen_text_is_generic_and_encrypted(client, db_session, seed_data, sent):
    login(client, "resident@test")
    assert register(client) == 204
    uid = seed_data["resident"].id
    notify.notify(db_session, [uid], "Yeni borç: Demo Kişi", "1.500,00 ₺ borcunuz var", link="/debts/7")
    url, body, headers = sent.pop()
    note = db_session.query(models.Notification).one()
    assert url == FCM + "a" and headers["authorization"].startswith("vapid t=")
    assert body == {"body": push.KINDS["debts"][1], "link": f"/notifications/{note.id}/go"}

    notify.notify(db_session, [uid], "Yeni duyuru", link="/announcements")  # bu konu seçilmedi
    assert sent == []
    notify.notify(db_session, [uid], "Parola yenileme isteği: Demo Kişi", link="/invites?kisi=3")
    assert sent.pop()[1]["body"] == push.OTHER_TEXT
    notify.notify(db_session, [seed_data["other"].id], "Yeni mesaj", link="/messages/1")
    assert sent == []


@pytest.mark.parametrize("over", [
    {"endpoint": "https://127.0.0.1/x"}, {"endpoint": "http://fcm.googleapis.com/x"},
    {"endpoint": "https://fcm.googleapis.com.example.com/x"}, {"endpoint": "https://fcm.googleapis.com:8010/x"},
    {"endpoint": "https://x@127.0.0.1/fcm.googleapis.com"}, {"p256dh": "kisa"}, {"auth": ""}, {"kinds": ["baska"]},
])
def test_bad_subscription_is_refused(client, db_session, seed_data, sent, over):
    login(client, "resident@test")
    assert register(client, **over) == 400
    assert devices(db_session) == {}


def test_needs_login_and_key(client, db_session, seed_data, sent, monkeypatch):
    assert register(client) == 303
    login(client, "resident@test")
    assert 'data-anahtar="' in client.get("/hesabim").text
    monkeypatch.setattr(config, "PUSH_KEY", "")
    assert register(client) == 400
    assert 'data-anahtar="' not in client.get("/hesabim").text


def test_logout_and_switch_off_remove_the_device(client, db_session, seed_data, sent):
    login(client, "resident@test")
    register(client)
    assert client.get("/hesabim").text.count("checked") == 2
    assert client.post("/push/off").status_code == 204
    assert devices(db_session) == {}
    register(client)
    client.get("/logout")
    assert devices(db_session) == {}


def test_password_change_silences_other_devices(client, db_session, seed_data, sent):
    uid = seed_data["resident"].id
    login(client, "resident@test")
    register(client, "eski")
    client.cookies.delete(push.COOKIE)
    register(client, "bu")
    client.post("/hesabim/parola", data={"current": "test1234", "password": "yeniparola1", "password2": "yeniparola1"})
    db_session.expire_all()
    notify.notify(db_session, [uid], "Yeni mesaj", link="/messages/1")
    assert [u for u, _, _ in sent] == [FCM + "bu"]
    seed_data["resident"].is_active = False
    db_session.commit()
    notify.notify(db_session, [uid], "Yeni mesaj", link="/messages/1")
    assert len(sent) == 1


def test_next_person_on_the_same_phone(client, db_session, seed_data, sent):
    login(client, "resident@test")
    register(client)
    cookie = client.cookies[push.COOKIE]
    client.cookies.delete(config.SESSION_COOKIE)  # oturumun süresi doldu, çıkış yapılmadı
    login(client, "admin@test")
    assert devices(db_session) == {}
    register(client)
    assert devices(db_session) == {"a": seed_data["admin"].id}
    client.cookies.clear()
    client.cookies.set(push.COOKIE, cookie + "x")  # uydurma çerez başkasının kaydını silemez
    login(client, "resident@test")
    client.post("/push/off")
    assert devices(db_session) == {"a": seed_data["admin"].id}


def test_dead_and_surplus_devices_are_dropped(client, db_session, seed_data, sent):
    login(client, "resident@test")
    for i in range(push.MAX_DEVICES + 2):
        register(client, str(i))
    assert set(devices(db_session)) == {str(i) for i in range(2, push.MAX_DEVICES + 2)}
    register(client, "silinmis")
    notify.notify(db_session, [seed_data["resident"].id], "Yeni mesaj", link="/messages/1")
    assert "silinmis" not in devices(db_session)


def test_install_files(client):
    page = client.get("/login").text
    assert '/static/manifest.json"' in page
    for icon in client.get("/static/manifest.json").json()["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"
    worker = client.get("/static/sw.js")
    assert worker.headers["service-worker-allowed"] == "/" and "İnternet yok" in worker.text
    assert "caches" not in worker.text  # hiçbir sayfa cihazda saklanmaz
