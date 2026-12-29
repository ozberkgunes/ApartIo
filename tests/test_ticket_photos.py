"""Talebe fotoğraf ekleme: sınır, sıkıştırma, gizli bilgilerin silinmesi, erişim."""
import os
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select

from app import config, models
from app.services import photos


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    return tmp_path / "uploads"


def login(client, email):
    client.cookies.clear()
    client.post("/login", data={"email": email, "password": "test1234"})


def picture(size=(3000, 2000), fmt="JPEG", noise=False, **kw):
    if noise:  # sıkışması en zor resim
        image = Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))
    else:
        image = Image.linear_gradient("L").resize(size).convert("RGB")
    out = BytesIO()
    image.save(out, fmt, **kw)
    return out.getvalue()


def send(client, seed_data, *files):
    return client.post("/tickets/new", follow_redirects=False, data={
        "apartment_id": seed_data["apartments"][0].id, "category": "fault", "title": "Musluk", "description": "damlıyor"},
        files=[("photos", f) for f in files] or None)


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_two_photos_saved_small_and_shown(client, db_session, seed_data, upload_dir):
    login(client, "resident@test")
    r = send(client, seed_data, ("a.jpg", picture(), "image/jpeg"), ("b.png", picture(fmt="PNG"), "image/png"))
    assert r.status_code == 303 and "err=" not in r.headers["location"]
    page = client.get(r.headers["location"], headers={"X-Pencere": "1"}).text
    saved = db_session.scalars(select(models.TicketPhoto)).all()
    assert len(saved) == 2 and len(list(upload_dir.iterdir())) == 2
    for photo in saved:
        assert f'src="/ticket-photos/{photo.id}"' in page
        got = client.get(f"/ticket-photos/{photo.id}")
        assert got.headers["content-type"] == "image/webp" and "private" in got.headers["cache-control"]
        with Image.open(BytesIO(got.content)) as image:
            assert image.format == "WEBP" and max(image.size) == photos.MAX_SIDE
        assert photo.size == len(got.content) <= photos.TARGET_SIZE


def test_ticket_without_photo_still_works(client, db_session, seed_data):
    login(client, "resident@test")
    assert send(client, seed_data).status_code == 303
    # Gerçek tarayıcı, dosya seçilmese de boş bir dosya alanı gönderir
    body = "".join(f'--x\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in {
        "apartment_id": seed_data["apartments"][0].id, "category": "fault", "title": "t", "description": "d"}.items())
    body += '--x\r\nContent-Disposition: form-data; name="photos"; filename=""\r\nContent-Type: application/octet-stream\r\n\r\n\r\n--x--\r\n'
    r = client.post("/tickets/new", content=body, headers={"Content-Type": "multipart/form-data; boundary=x"}, follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"]
    assert count(db_session, models.Ticket) == 2 and count(db_session, models.TicketPhoto) == 0


@pytest.mark.parametrize("files", [
    [("a.jpg", picture((50, 50)), "image/jpeg")] * 3,
    [("a.jpg", b"resim degil", "image/jpeg")],
    [("a.jpg", b"", "image/jpeg")],
    [("a.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>", "image/svg+xml")],
    [("a.gif", picture((50, 50), "GIF"), "image/gif")],
    [("a.jpg", picture()[:5000], "image/jpeg")],  # yarım kalmış dosya
    [("ok.jpg", picture((50, 50)), "image/jpeg"), ("a.jpg", b"x" * (config.MAX_UPLOAD_SIZE + 1), "image/jpeg")],
])
def test_bad_upload_creates_nothing(client, db_session, seed_data, upload_dir, files):
    login(client, "resident@test")
    assert "err=" in send(client, seed_data, *files).headers["location"]
    assert count(db_session, models.Ticket) == 0 and not upload_dir.exists()


def test_huge_dimensions_rejected():
    with pytest.raises(photos.PhotoError):
        photos.compress(picture((9000, 7000), "PNG"))


def test_location_removed_and_orientation_applied():
    exif = Image.Exif()
    exif[0x0112] = 6  # telefon yan tutulmuş
    exif[0x010F] = "GIZLI-MARKA"
    exif.get_ifd(0x8825)[1] = "N"
    source = picture((400, 200), exif=exif)
    assert b"GIZLI-MARKA" in source
    data = photos.compress(source)
    with Image.open(BytesIO(data)) as image:
        assert image.size == (200, 400) and not image.getexif()  # küçük resim büyütülmez
    assert b"GIZLI-MARKA" not in data and b"EXIF" not in data


def test_worst_case_is_much_smaller():
    source = picture((1600, 1200), noise=True, quality=95)
    assert len(photos.compress(source)) < len(source) / 4


def test_photo_access(client, db_session, seed_data):
    login(client, "resident@test")
    send(client, seed_data, ("a.jpg", picture((60, 60)), "image/jpeg"))
    url = f"/ticket-photos/{db_session.scalar(select(models.TicketPhoto.id))}"
    other = models.User(email="baska@test", full_name="Başka", role="resident", password_hash=seed_data["resident"].password_hash)
    db_session.add(other)
    db_session.commit()
    for email, status in (("resident@test", 200), ("manager@test", 200), ("admin@test", 200), ("baska@test", 403)):
        login(client, email)
        assert client.get(url).status_code == status, email
    client.cookies.clear()
    assert client.get(url, follow_redirects=False).status_code == 303


def test_form_is_a_window_on_the_list_page(client, db_session, seed_data):
    login(client, "resident@test")
    page = client.get("/tickets").text
    assert 'data-bs-target="#yeniTalep"' in page and 'action="/tickets/new"' in page
    own, other = seed_data["apartments"][0], seed_data["apartments"][2]
    assert f'<option value="{own.id}">' in page and f'<option value="{other.id}">' not in page
    assert client.get("/tickets/new", follow_redirects=False).headers["location"] == "/tickets#yeni"
    # Dairesi olmayanın açacak talebi yok: düğme de pencere de çıkmaz
    db_session.add(models.User(email="yok@test", full_name="Dairesiz", role="resident", password_hash=seed_data["resident"].password_hash))
    db_session.commit()
    login(client, "yok@test")
    assert "yeniTalep" not in client.get("/tickets").text
