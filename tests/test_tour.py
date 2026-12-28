"""Tanıtım turu: kişi başına bir kez, role göre içerik."""
import re

import pytest

from app import models

MARK = 'id="tanitim"'


def login(client, email):
    client.post("/login", data={"email": email, "password": "test1234"})


@pytest.mark.parametrize("email", ["admin@test", "manager@test", "resident@test"])
def test_tour_shown_until_seen_then_never(client, db_session, seed_data, email):
    login(client, email)
    assert MARK in client.get("/").text
    assert MARK in client.get("/").text  # yarıda kalırsa (sayfa yenileme) kaybolmaz
    assert client.post("/tour/seen").status_code == 204
    assert MARK not in client.get("/").text
    client.get("/logout")
    login(client, email)
    assert MARK not in client.get("/").text


def test_tour_is_per_user_and_dashboard_only(client, db_session, seed_data):
    login(client, "admin@test")
    assert MARK not in client.get("/apartments").text
    client.post("/tour/seen")
    first = db_session.get(models.User, seed_data["admin"].id).tour_seen_at
    client.post("/tour/seen")
    assert db_session.get(models.User, seed_data["admin"].id).tour_seen_at == first
    login(client, "resident@test")
    assert MARK in client.get("/").text


@pytest.mark.parametrize("email", ["admin@test", "manager@test", "resident@test"])
def test_tour_targets_exist_in_users_menu(client, seed_data, email):
    login(client, email)
    html = client.get("/").text
    tour = html[html.index(MARK):]
    menu = html[: html.index("</nav>")]
    paths = re.findall(r"a\[href=(?:'|&#39;)(/[a-z-]+)", tour)
    assert len(paths) >= 6
    for path in paths:
        assert f'href="{path}"' in menu
    for text in re.findall(r"<div data-baslik[^>]*>([^<]+)</div>", tour):
        assert len(re.findall(r"[.!?](?:\s|$)", text)) <= 3


def test_tour_seen_requires_login(client, seed_data):
    r = client.post("/tour/seen", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
